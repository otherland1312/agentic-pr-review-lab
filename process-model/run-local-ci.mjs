// Model a PR, then execute its locally runnable jobs with the executor.
//   node run-local-ci.mjs <PR number> [job name regex]
import { execFileSync } from 'node:child_process';

const [number, filter] = [process.argv[2], process.argv[3]];
const post = async (url, body) => (await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })).json();
const pr = JSON.parse(execFileSync('node', [new URL('./fetch-pr.mjs', import.meta.url).pathname, number], { encoding: 'utf8' })).pr;
const plan = await post('http://127.0.0.1:8090/pr/plan', { pr });
const re = filter ? new RegExp(filter) : null;
// Install & Build first, like CI's dependency order
const jobs = plan.executable.filter((j) => !re || re.test(j.name)).sort((a, b) => (a.name === 'Install & Build' ? -1 : b.name === 'Install & Build' ? 1 : 0));
console.log(`PR #${number} @ ${pr.headSha.slice(0, 10)}: executing ${jobs.length} jobs; not local: ${plan.notLocal.length}`);
const { id } = await post('http://127.0.0.1:8091/runs', { sha: pr.headSha, jobs });
console.log(`run ${id}`);
for (;;) {
	await new Promise((r) => setTimeout(r, 15000));
	const run = await (await fetch(`http://127.0.0.1:8091/runs/${id}`)).json();
	const done = run.results.filter((r) => r.status !== 'running').map((r) => `${r.status === 'passed' ? '✓' : '✗'} ${r.name} (${Math.round(r.durationMs / 1000)}s)`);
	process.stdout.write(`\r${run.status} ${done.length}/${jobs.length}   `);
	if (['done', 'error'].includes(run.status)) {
		console.log(`\n${run.error ? `ERROR ${run.error}` : ''}`);
		// Compare with GitHub's real check runs on the same commit
		const real = JSON.parse(execFileSync('gh', ['api', '--paginate', '--slurp', `repos/n8n-io/n8n/commits/${pr.headSha}/check-runs?per_page=100`], { encoding: 'utf8' }))
			.flatMap((pg) => pg.check_runs).map((c) => ({ name: c.name, conclusion: c.conclusion }));
		let agree = 0, total = 0;
		for (const r of run.results) {
			const short = r.name.replace(/^.*?::/, '');
			const hits = real.filter((c) => c.name === short);
			const gh = hits.length === 0 ? 'no check run' : hits.some((c) => c.conclusion === 'failure') ? 'failed' : hits.every((c) => c.conclusion === 'success') ? 'passed' : hits.map((c) => c.conclusion).join('/');
			const ok = gh === r.status;
			if (gh !== 'no check run') { total++; if (ok) agree++; }
			console.log(`${ok ? '✓' : '✗'} ${short}: local ${r.status} (${Math.round(r.durationMs / 1000)}s) | GitHub ${gh}`);
		}
		console.log(`AGREEMENT ${agree}/${total}`);
		break;
	}
}
