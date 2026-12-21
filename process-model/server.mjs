// HTTP front for the as-is process model, called by the n8n workflow.
//   HOST=172.18.0.1 PORT=8090 node server.mjs
// Binds only to the compose network gateway: reachable from n8n, not from the LAN.
import { appendFileSync, existsSync, mkdirSync, readFileSync } from 'node:fs';
import http from 'node:http';

import { modelPrEvent } from './model.mjs';
import { fetchPr } from './validate.mjs';

const HOST = process.env.HOST ?? '127.0.0.1';
const PORT = Number(process.env.PORT ?? 8090);

function summarize(model) {
	const workflows = model.workflows.map((w) => ({
		file: w.file,
		event: w.event,
		fires: w.fires,
		reason: w.reason,
		jobs: Object.values(w.jobs).map((j) => ({ name: j.name, result: j.result, why: j.why, calls: j.calls ?? null })),
	}));
	const fired = workflows.filter((w) => w.fires);
	const jobs = fired.flatMap((w) => w.jobs.map((j) => ({ ...j, workflow: w.file })));
	// Jobs skipped only because the author is a bot: n8n's "bot exemptions".
	const botExemptions = jobs.filter((j) => j.result === 'skipped' && /user\.type\s*!=\s*'Bot'/.test(j.why));
	const ci = fired.find((w) => w.file === 'ci-pull-requests.yml');
	const rc = ci?.jobs.find((j) => j.name === 'Required Checks');
	return {
		pr: model.pr,
		gates: model.gates,
		requiredChecks: rc ? { result: rc.result, note: 'jobs predicted to run are assumed to pass (not executed)' } : null,
		botExemptions: botExemptions.map((j) => `${j.workflow} › ${j.name}`),
		counts: { workflowsFired: fired.length, jobsRun: jobs.filter((j) => j.result === 'success').length, jobsSkipped: jobs.filter((j) => j.result === 'skipped').length, unknown: jobs.filter((j) => j.result === 'unknown').length },
		workflows: fired,
		notFired: workflows.filter((w) => !w.fires).map((w) => ({ file: w.file, event: w.event, reason: w.reason })),
	};
}

// Flatten the model into job instances and decide which ones we can execute locally.
const NOT_LOCAL = [
	[/install-browsers|playwright test|test:dev-server-smoke|n8n-containers|test:container|distribute-tests/, 'needs browsers or the e2e container stack (or only feeds e2e)'],
	[/\bgh (api|pr|release)\b|GITHUB_TOKEN|GH_TOKEN/, 'needs the GitHub API'],
	[/docker (build|buildx|push|load)|build-n8n-docker|docker-registry/, 'needs Docker image builds'],
	[/chromatic|codecov|slack/i, 'external service'],
];
export function executablePlan(model) {
	const out = [];
	const walk = (wf, jobs, prefix) => {
		for (const j of Object.values(jobs)) {
			if (j.result !== 'success') continue;
			const label = prefix ? `${prefix} / ${j.name}` : j.name;
			if (j.children) { walk(wf, j.children, j.name); continue; }
			for (const inst of j.instances ?? []) {
				const name = prefix ? `${prefix} / ${inst.name}` : inst.name;
				const runnable = inst.plan.steps.filter((s) => s.kind === 'run' || (s.kind === 'setup' && (s.install || s.build)));
				const text = runnable.map((s) => `${s.cmd ?? ''} ${s.install ?? ''} ${s.build ?? ''}`).join('\n');
				const blocked = NOT_LOCAL.find(([re]) => re.test(text));
				let reason = null;
				if (inst.dynamicMatrix) reason = 'matrix computed at runtime (e2e shards)';
				else if (blocked) reason = blocked[1];
				else if (runnable.length === 0) reason = 'no local commands (aggregator or external actions only)';
				out.push({ key: `${wf.file}::${name}`, workflow: wf.file, name, timeoutMinutes: inst.timeoutMinutes, executable: !reason, reason, plan: inst.plan });
			}
		}
	};
	for (const wf of model.workflows.filter((w) => w.fires)) walk(wf, wf.jobs, '');
	return out;
}

// ---- PR Council calibration ----------------------------------------------------------
const CAL = () => `${process.env.DATA_DIR ?? '/data'}/calibration`;
const MAX_CONTEXT = 24000;
// Review context for one real PR at the commit the real PR Council reviewed. The real verdict travels as _truth
// and is never put into the context.
function calibrationCase(x) {
	let diff = x.files.map((f) => `--- ${f.filename} (+${f.additions} -${f.deletions})\n${f.patch || '(binary or too large)'}`).join('\n\n');
	if (diff.length > MAX_CONTEXT) diff = `${diff.slice(0, MAX_CONTEXT)}\n… (diff truncated; ${x.files.length} files total)`;
	const context = [
		`PR #${x.number}: ${x.title}`,
		`Author: ${x.author.login} (${x.author.type}) · labels: ${x.labels.join(', ') || 'none'}`,
		`Required CI state at the reviewed commit: ${x.ci_state}`,
		`Another unresolved PR for the same closing ticket exists: ${x.duplicate_open_sibling ? 'yes' : 'no'}`,
		'', 'PR description:', x.body, '', `Diff (${x.files.length} files):`, diff,
	].join('\n');
	return { number: x.number, split: x.split, ci_state: x.ci_state, duplicate: x.duplicate_open_sibling, review_context: context,
		_truth: { verdict: x.verdict, gate_reasons: x.gate_reasons, clusters: x.clusters, confirmed: x.confirmed, inline: x.inline.map((c) => c.body.split('\n')[0]) } };
}
function scoreRun(run) {
	const file = `${CAL()}/results-${run}.jsonl`;
	if (!existsSync(file)) return { error: 'no results' };
	const rows = readFileSync(file, 'utf8').trim().split('\n').map((l) => JSON.parse(l));
	const coarse = (v) => (['approve', 'approve-with-comments'].includes(v) ? 'pass' : 'stop');
	const labels = ['approve', 'approve-with-comments', 'escalate-human', 'request-changes'];
	const confusion = Object.fromEntries(labels.map((t) => [t, Object.fromEntries(labels.map((p) => [p, 0]))]));
	let exact = 0, coarseOk = 0;
	for (const r of rows) {
		if (confusion[r.truth]?.[r.predicted] !== undefined) confusion[r.truth][r.predicted]++;
		if (r.truth === r.predicted) exact++;
		if (coarse(r.truth) === coarse(r.predicted)) coarseOk++;
	}
	return { run, n: rows.length, exact, coarse: coarseOk, exactRate: +(exact / rows.length).toFixed(2), coarseRate: +(coarseOk / rows.length).toFixed(2), confusion_truth_x_predicted: confusion };
}

http.createServer(async (req, res) => {
	const reply = (status, body) => { res.writeHead(status, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(body)); };
	try {
		if (req.method === 'GET' && req.url === '/health') return reply(200, { ok: true });
		let raw = '';
		for await (const c of req) raw += c;
		const body = raw ? JSON.parse(raw) : {};
		if (req.method === 'POST' && req.url === '/pr/model') {
			const pr = body.pr ?? fetchPr(Number(body.number));
			if (body.authorType) pr.author = { ...pr.author, type: body.authorType };
			if (body.labels) pr.labels = body.labels;
			const event = { name: 'pull_request', action: body.action ?? 'opened' };
			return reply(200, { ...summarize(modelPrEvent(pr, event)), source: pr.number ? `github.com/n8n-io/n8n/pull/${pr.number}` : 'local' });
		}
		if (req.method === 'POST' && req.url === '/pr/plan') {
			const pr = body.pr ?? fetchPr(Number(body.number));
			if (body.authorType) pr.author = { ...pr.author, type: body.authorType };
			const jobs = executablePlan(modelPrEvent(pr, { name: 'pull_request', action: body.action ?? 'opened' }));
			return reply(200, { sha: pr.headSha, executable: jobs.filter((j) => j.executable), notLocal: jobs.filter((j) => !j.executable).map(({ key, reason }) => ({ key, reason })) });
		}
		// ---- generic LLM batch jobs: /data/jobs/<job>/items.json -> results.jsonl ----
		if (req.method === 'POST' && req.url === '/jobs/items') {
			const dir = `${process.env.DATA_DIR ?? '/data'}/jobs/${body.job}`;
			const items = JSON.parse(readFileSync(`${dir}/items.json`, 'utf8'));
			const done = existsSync(`${dir}/results.jsonl`) ? new Set(readFileSync(`${dir}/results.jsonl`, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l).id)) : new Set();
			const shards = Number(body.shards ?? 1), shard = Number(body.shard ?? 0), limit = Number(body.limit ?? 1e9);
			const todo = items.filter((x, i) => i % shards === shard && !done.has(x.id)).slice(0, limit);
			return reply(200, { job: body.job, total: items.length, done: done.size, items: todo });
		}
		if (req.method === 'POST' && req.url === '/jobs/result') {
			const dir = `${process.env.DATA_DIR ?? '/data'}/jobs/${body.job}`;
			appendFileSync(`${dir}/results.jsonl`, `${JSON.stringify(body)}\n`);
			return reply(200, { ok: true });
		}
		if (req.method === 'POST' && req.url === '/calibration/cases') {
			const all = JSON.parse(readFileSync(`${CAL()}/dataset.json`, 'utf8'));
			const cases = all.filter((x) => !body.split || x.split === body.split).filter((x) => !body.numbers || body.numbers.includes(x.number)).map(calibrationCase);
			return reply(200, { run: body.run ?? `run-${Date.now()}`, cases });
		}
		if (req.method === 'POST' && req.url === '/calibration/result') {
			mkdirSync(CAL(), { recursive: true });
			appendFileSync(`${CAL()}/results-${body.run}.jsonl`, `${JSON.stringify(body)}\n`);
			return reply(200, { ok: true });
		}
		if (req.method === 'POST' && req.url === '/calibration/score') return reply(200, scoreRun(body.run));
		if (req.method === 'POST' && req.url === '/outcome') {
			// ⑧ Outcome log: one JSON line per processed ticket (as-is n8n keeps close reasons as free text)
			mkdirSync(process.env.DATA_DIR ?? '/data', { recursive: true });
			appendFileSync(`${process.env.DATA_DIR ?? '/data'}/outcomes.jsonl`, `${JSON.stringify({ at: new Date().toISOString(), ...body })}\n`);
			return reply(200, { ok: true });
		}
		if (req.method === 'POST' && req.url === '/pr/fetch') return reply(200, fetchPr(Number(body.number)));
		return reply(404, { error: 'not found' });
	} catch (e) {
		reply(500, { error: String(e.message ?? e) });
	}
}).listen(PORT, HOST, () => console.log(`process model on http://${HOST}:${PORT}`));
