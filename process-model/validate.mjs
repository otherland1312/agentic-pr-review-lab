// Compare the as-is model with GitHub's real check runs for a PR.
//   node validate.mjs 40152 [more PR numbers]
import { execFileSync } from 'node:child_process';

import { modelPrEvent } from './model.mjs';

const gh = (path) => JSON.parse(execFileSync('gh', ['api', '--paginate', '--slurp', path], { encoding: 'utf8', maxBuffer: 64 << 20 })).flat();

export function fetchPr(number) {
	const [p] = gh(`repos/n8n-io/n8n/pulls/${number}`);
	const files = gh(`repos/n8n-io/n8n/pulls/${number}/files?per_page=100`).map((f) => ({ filename: f.filename, additions: f.additions }));
	return {
		number,
		title: p.title,
		draft: p.draft,
		headRef: p.head.ref,
		headSha: p.head.sha,
		baseRef: p.base.ref,
		baseSha: p.base.sha,
		fork: p.head.repo?.full_name !== 'n8n-io/n8n',
		author: { login: p.user.login, type: p.user.type },
		labels: p.labels.map((l) => l.name),
		files,
	};
}

export function fetchCheckRuns(sha) {
	const pages = gh(`repos/n8n-io/n8n/commits/${sha}/check-runs?per_page=100`);
	return pages.flatMap((pg) => pg.check_runs ?? []).map((c) => ({ name: c.name, conclusion: c.conclusion ?? c.status }));
}

export function compare(model, runs) {
	const rows = [];
	for (const wf of model.workflows.filter((w) => w.fires)) {
		for (const job of Object.values(wf.jobs)) {
			if (String(job.name).includes('${{')) continue; // matrix-templated names
			const cands = runs.filter((r) => r.name === job.name || r.name.startsWith(`${job.name} / `) || r.name.startsWith(`${job.name} (`));
			const actual = cands.length === 0 ? 'missing' : cands.every((c) => c.conclusion === 'skipped') ? 'skipped' : 'ran';
			const predicted = job.result === 'success' ? 'ran' : job.result;
			rows.push({ workflow: wf.file, job: job.name, predicted, actual, agree: actual === 'missing' ? null : predicted === actual, why: job.why });
		}
	}
	return rows;
}

if (import.meta.url === `file://${process.argv[1]}`) {
	const totals = { agree: 0, disagree: 0, missing: 0 };
	for (const n of process.argv.slice(2).map(Number)) {
		const pr = fetchPr(n);
		const model = modelPrEvent(pr, { name: 'pull_request', action: 'opened' });
		const rows = compare(model, fetchCheckRuns(pr.headSha));
		const dis = rows.filter((r) => r.agree === false);
		const agree = rows.filter((r) => r.agree === true).length;
		const missing = rows.filter((r) => r.agree === null).length;
		totals.agree += agree; totals.disagree += dis.length; totals.missing += missing;
		console.log(`\n#${n} by ${pr.author.login} (${pr.author.type}), ${pr.files.length} files | agree ${agree}, disagree ${dis.length}, no check run ${missing}`);
		console.log(`  gates: size ${model.gates.size.nonTestAdditions}/${model.gates.size.limit}, required teams [${Object.keys(model.gates.requiredTeams).join(', ')}]`);
		for (const r of dis) console.log(`  ✗ ${r.workflow} › ${r.job}: predicted ${r.predicted}, actual ${r.actual} — ${r.why.slice(0, 120)}`);
	}
	console.log(`\nTOTAL agree ${totals.agree}, disagree ${totals.disagree}, no check run ${totals.missing}`);
}
