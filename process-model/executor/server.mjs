// Executor: runs job plans from the as-is model on a real checkout, in throwaway runner
// containers that mirror n8n's CI toolchain (node 26.5.1, pnpm 12.4.2).
//   POST /runs {sha, jobs:[{key, name, timeoutMinutes, plan:{env, steps}}], network?:'on'|'off'} -> {id}
//   GET  /runs/:id -> status and per-job results
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import http from 'node:http';
import { join } from 'node:path';

const ROOT = process.env.CI_WORK ?? '<PROJECT_ROOT>/ci-work';
const IMAGE = process.env.RUNNER_IMAGE ?? 'n8n-ci-runner:26.5.1';
const REPO_URL = 'https://github.com/n8n-io/n8n.git';
const runs = new Map();

function sh(cmd, args, opts = {}) {
	return new Promise((resolve) => {
		const p = spawn(cmd, args, { ...opts, stdio: ['ignore', 'pipe', 'pipe'] });
		let out = '';
		p.stdout.on('data', (d) => { out += d; if (out.length > 4e6) out = out.slice(-2e6); });
		p.stderr.on('data', (d) => { out += d; if (out.length > 4e6) out = out.slice(-2e6); });
		const timer = opts.timeoutMs ? setTimeout(() => p.kill('SIGKILL'), opts.timeoutMs) : null;
		p.on('close', (code) => { if (timer) clearTimeout(timer); resolve({ code, out }); });
	});
}

async function checkout(run) {
	const dir = join(ROOT, 'runs', run.id, 'repo');
	mkdirSync(dir, { recursive: true });
	for (const args of [['init', '-q'], ['remote', 'add', 'origin', REPO_URL], ['fetch', '-q', '--depth=1', 'origin', run.sha], ['checkout', '-q', 'FETCH_HEAD']]) {
		const r = await sh('git', args, { cwd: dir });
		if (r.code !== 0) throw new Error(`git ${args[0]} failed: ${r.out.slice(-500)}`);
	}
	return dir;
}

// One job = one container, like one GitHub runner. Steps run with `bash -e`, stop at the first failure.
function jobScript(job, installed) {
	const lines = ['set -u', 'export GITHUB_OUTPUT=/tmp/gh_output GITHUB_ENV=/tmp/gh_env GITHUB_STEP_SUMMARY=/tmp/gh_summary GITHUB_PATH=/tmp/gh_path', 'touch /tmp/gh_output /tmp/gh_env /tmp/gh_summary /tmp/gh_path', 'step() { echo "::step::$1::start"; }', 'done_step() { echo "::step::$1::exit=$2"; }'];
	job.plan.steps.forEach((st, i) => {
		if (st.kind === 'setup') {
			const install = installed && /--filter/.test(st.install) ? '' : st.install; // never prune a full install with a filtered one
			const body = [install, st.build].filter(Boolean).join(' && ');
			if (!body) return;
			lines.push(`step ${i}`, `bash -e -c ${JSON.stringify(body)}; rc=$?; done_step ${i} $rc; [ $rc -eq 0 ] || exit $rc`);
		} else if (st.kind === 'run') {
			const env = Object.entries(st.env ?? {}).map(([k, v]) => `export ${k}=${JSON.stringify(String(v))}`).join('; ');
			lines.push(`step ${i}`, `cat > /tmp/step_${i}.sh <<'N8N_STEP_EOF'\n${env}\n${st.cmd}\nN8N_STEP_EOF`, `bash -e /tmp/step_${i}.sh; rc=$?; done_step ${i} $rc; [ $rc -eq 0 ] || exit $rc`);
		}
	});
	return lines.join('\n');
}

async function runJob(run, dir, job) {
	const res = { key: job.key, name: job.name, status: 'running', startedAt: new Date().toISOString() };
	run.results.push(res);
	const installed = existsSync(join(dir, 'node_modules', '.modules.yaml'));
	const scriptPath = join(ROOT, 'runs', run.id, `${res.key.replace(/[^\w.-]+/g, '_')}.sh`);
	writeFileSync(scriptPath, jobScript(job, installed));
	const env = Object.entries(job.plan.env ?? {}).flatMap(([k, v]) => ['-e', `${k}=${v}`]);
	const started = Date.now();
	const r = await sh('docker', ['run', '--rm', '--name', `n8n-ci-${run.id}-${run.results.length}`,
		...(run.network === 'off' ? ['--network', 'none'] : []),
		'--cpus', '8', '--memory', '16g',
		'-v', `${dir}:/w`, '-v', `${join(ROOT, 'pnpm-store')}:/pnpm-store`, '-v', `${join(ROOT, 'turbo-cache')}:/turbo-cache`,
		'-v', `${scriptPath}:/job.sh:ro`,
		'-e', 'npm_config_store_dir=/pnpm-store', '-e', 'TURBO_CACHE_DIR=/turbo-cache', ...env,
		IMAGE, 'bash', '/job.sh'], { timeoutMs: (job.timeoutMinutes ?? 60) * 60_000 });
	const steps = [...r.out.matchAll(/::step::(\d+)::exit=(\d+)/g)].map((m) => ({ index: Number(m[1]), exitCode: Number(m[2]) }));
	Object.assign(res, {
		status: r.code === 0 ? 'passed' : 'failed',
		exitCode: r.code,
		durationMs: Date.now() - started,
		steps,
		logTail: r.out.replace(/::step::\d+::(start|exit=\d+)\n?/g, '').slice(-6000),
	});
	writeFileSync(join(ROOT, 'runs', run.id, `${res.key.replace(/[^\w.-]+/g, '_')}.log`), r.out);
}

async function execute(run) {
	try {
		run.status = 'checkout';
		const dir = await checkout(run);
		run.status = 'running';
		for (const job of run.jobs) await runJob(run, dir, job);
		run.status = 'done';
	} catch (e) {
		run.status = 'error';
		run.error = String(e.message ?? e);
	}
	run.finishedAt = new Date().toISOString();
	writeFileSync(join(ROOT, 'runs', run.id, 'run.json'), JSON.stringify(run, null, 2));
}

http.createServer(async (req, res) => {
	const reply = (s, b) => { res.writeHead(s, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(b)); };
	try {
		if (req.method === 'GET' && req.url === '/health') return reply(200, { ok: true });
		const m = req.url.match(/^\/runs\/([\w-]+)$/);
		if (req.method === 'GET' && m) {
			const run = runs.get(m[1]) ?? (existsSync(join(ROOT, 'runs', m[1], 'run.json')) ? JSON.parse(readFileSync(join(ROOT, 'runs', m[1], 'run.json'), 'utf8')) : null);
			return run ? reply(200, run) : reply(404, { error: 'unknown run' });
		}
		if (req.method === 'POST' && req.url === '/runs') {
			let raw = '';
			for await (const c of req) raw += c;
			const body = JSON.parse(raw);
			if (!/^[0-9a-f]{40}$/.test(body.sha ?? '')) return reply(400, { error: 'sha (40 hex) required' });
			const id = `${Date.now().toString(36)}-${body.sha.slice(0, 7)}`;
			const run = { id, sha: body.sha, network: body.network ?? 'on', status: 'queued', jobs: body.jobs ?? [], results: [], createdAt: new Date().toISOString() };
			runs.set(id, run);
			execute(run);
			return reply(202, { id });
		}
		return reply(404, { error: 'not found' });
	} catch (e) {
		reply(500, { error: String(e.message ?? e) });
	}
}).listen(Number(process.env.PORT ?? 8091), '0.0.0.0', () => console.log('executor on :8091'));
