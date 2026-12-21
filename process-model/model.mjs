// As-is model of n8n's PR CI: which workflows fire and which jobs run or skip for a
// given PR event, evaluated from n8n's real workflow YAMLs. Where n8n's CI computes
// values (ci-filter flags, affected packages, size, owners), we call n8n's own code.
import { execFileSync } from 'node:child_process';
import { readdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

import { evaluateIf, interpolate } from './gh-expr.mjs';

export const REPO = process.env.N8N_REPO ?? '<PROJECT_ROOT>/upstream/n8n';
const require = createRequire(join(REPO, 'package.json'));
const YAML = require('yaml');

const n8n = {
	ciFilter: await import(join(REPO, '.github/actions/ci-filter/ci-filter.mjs')),
	owners: await import(join(REPO, '.github/scripts/owners/owners.mjs')),
	size: await import(join(REPO, '.github/scripts/quality/check-pr-size.mjs')),
};

const PR_EVENTS = new Set(['pull_request', 'pull_request_target']);
const DEFAULT_PR_TYPES = ['opened', 'synchronize', 'reopened'];

export function loadWorkflows(dir = join(REPO, '.github/workflows')) {
	return readdirSync(dir)
		.filter((f) => /\.ya?ml$/.test(f))
		.map((file) => {
			const doc = YAML.parse(readFileSync(join(dir, file), 'utf8'));
			const on = doc.on ?? doc[true] ?? {};
			return { file, name: doc.name ?? file, on: normalizeOn(on), env: doc.env ?? {}, jobs: doc.jobs ?? {} };
		});
}

function normalizeOn(on) {
	if (typeof on === 'string') return { [on]: {} };
	if (Array.isArray(on)) return Object.fromEntries(on.map((e) => [e, {}]));
	return Object.fromEntries(Object.entries(on).map(([k, v]) => [k, v ?? {}]));
}

// gitignore-ish glob as GitHub uses for branches/paths filters
function globToRegExp(glob) {
	let re = '';
	for (let i = 0; i < glob.length; i++) {
		const c = glob[i];
		if (c === '*') {
			if (glob[i + 1] === '*') { re += '.*'; i++; if (glob[i + 1] === '/') i++; }
			else re += '[^/]*';
		} else if (c === '?') re += '[^/]';
		else re += c.replace(/[.+^${}()|[\]\\]/g, '\\$&');
	}
	return new RegExp(`^${re}$`);
}
const matchAny = (value, globs) => globs.some((g) => globToRegExp(g).test(value));

function pathsMatch(cfg, files) {
	if (cfg.paths) {
		// GitHub: a file is included by the last matching pattern (with ! negations)
		return files.some((f) => {
			let inc = false;
			for (const p of cfg.paths) {
				if (p.startsWith('!')) { if (globToRegExp(p.slice(1)).test(f)) inc = false; }
				else if (globToRegExp(p).test(f)) inc = true;
			}
			return inc;
		});
	}
	if (cfg['paths-ignore']) return files.some((f) => !matchAny(f, cfg['paths-ignore']));
	return true;
}

/** Which workflows does this PR event start, and why not the others? */
export function triggeredWorkflows(workflows, pr, event) {
	const out = [];
	for (const wf of workflows) {
		const cfg = wf.on[event.name];
		if (!cfg) continue;
		let reason = null;
		if (PR_EVENTS.has(event.name)) {
			const types = cfg.types ?? DEFAULT_PR_TYPES;
			if (!types.includes(event.action)) reason = `type ${event.action} not in [${types.join(', ')}]`;
			else if (cfg.branches && !matchAny(pr.baseRef, cfg.branches)) reason = `base ${pr.baseRef} not in branches`;
			else if (cfg['branches-ignore'] && matchAny(pr.baseRef, cfg['branches-ignore'])) reason = 'base branch ignored';
			else if (!pathsMatch(cfg, pr.files.map((f) => f.filename))) reason = 'no changed file matches paths filter';
		}
		out.push({ workflow: wf, fires: !reason, reason });
	}
	return out;
}

export function githubContext(pr, event) {
	return {
		event_name: event.name,
		repository: 'n8n-io/n8n',
		repository_owner: 'n8n-io',
		ref: `refs/pull/${pr.number}/merge`,
		head_ref: pr.headRef,
		base_ref: pr.baseRef,
		actor: pr.author.login,
		event: {
			action: event.action,
			label: event.label ? { name: event.label } : null,
			pull_request: {
				number: pr.number,
				title: pr.title,
				draft: pr.draft ?? false,
				user: { login: pr.author.login, type: pr.author.type },
				head: { ref: pr.headRef, repo: { full_name: pr.fork ? 'someone/n8n' : 'n8n-io/n8n', fork: !!pr.fork } },
				base: { ref: pr.baseRef },
				labels: (pr.labels ?? []).map((name) => ({ name })),
				author_association: pr.author.type === 'Bot' ? 'NONE' : 'MEMBER',
			},
		},
	};
}

// Values n8n's CI computes inside steps, reproduced with n8n's own code.
function computeStepOutputs(job, pr) {
	const steps = {};
	const changed = pr.files.map((f) => f.filename);
	for (const step of job.steps ?? []) {
		if (!step.id) continue;
		if (String(step.uses ?? '').includes('.github/actions/ci-filter') && step.with?.mode === 'filter') {
			const filters = n8n.ciFilter.parseFilters(String(step.with.filters ?? ''));
			const results = Object.fromEntries([...filters].map(([name, pats]) => [name, n8n.ciFilter.evaluateFilter(changed, pats)]));
			steps[step.id] = { outputs: { results: JSON.stringify(results), 'changed-files': changed.join('\n'), 'merge-base': pr.baseSha ?? '' } };
		}
		if (/janitor\/dist\/cli\.js affected-packages/.test(String(step.run ?? ''))) {
			steps[step.id] = { outputs: { list: affectedPackages(changed).join(' ') } };
		}
	}
	return steps;
}

export function affectedPackages(changedFiles) {
	try {
		const out = execFileSync('node', ['packages/quality/testing/janitor/dist/cli.js', 'affected-packages'], {
			cwd: REPO, env: { ...process.env, CHANGED_FILES: changedFiles.join('\n') }, encoding: 'utf8',
		});
		return out.split('\n').map((s) => s.trim()).filter(Boolean);
	} catch (e) {
		return [`<janitor failed: ${e.message.split('\n')[0]}>`];
	}
}

// Steps that only report to external services; skipped locally (recorded in the plan).
const REPORTING = [/send-build-stats/, /GITHUB_STEP_SUMMARY/, /turbo-critical-path/, /qa-metrics/, /slack/i];

function matrixCombos(strategy, ctx, status) {
	const m = strategy?.matrix;
	if (!m) return [{}];
	if (typeof m === 'string') {
		try { const v = interpolate(m, ctx, status); return Array.isArray(v?.include) ? v.include : [{ __dynamic: true }]; } catch { return [{ __dynamic: true }]; }
	}
	const keys = Object.keys(m).filter((k) => !['include', 'exclude'].includes(k));
	let combos = [{}];
	for (const k of keys) {
		let vals = m[k];
		if (typeof vals === 'string') { try { vals = interpolate(vals, ctx, status); } catch { vals = null; } }
		if (!Array.isArray(vals)) return [{ __dynamic: true }];
		combos = combos.flatMap((c) => vals.map((v) => ({ ...c, [k]: v })));
	}
	if (Array.isArray(m.include)) combos = keys.length ? combos : m.include;
	return combos.length ? combos : [{}];
}

// Execution plan of one job: setup (install/build), run commands, skipped external actions.
function jobPlan(job, ctx, status, wfEnv = {}) {
	const env = {};
	for (const [k, v] of Object.entries(wfEnv)) {
		try { const val = interpolate(String(v), ctx, status); env[k] = val === null || val === undefined ? '' : String(val); } catch { env[k] = ''; }
	}
	for (const [k, v] of Object.entries(job.env ?? {})) {
		try { const val = interpolate(String(v), { ...ctx, env }, status); env[k] = val === null || val === undefined ? '' : String(val); } catch { env[k] = ''; }
	}
	const steps = [];
	for (const st of job.steps ?? []) {
		const sctx = { ...ctx, env };
		let ok = true;
		try { if (st.if !== undefined) ok = evaluateIf(st.if, sctx, status); } catch { ok = true; }
		if (!ok) { steps.push({ kind: 'skip', name: st.name ?? st.uses ?? 'step', why: 'step if: false' }); continue; }
		const uses = String(st.uses ?? '');
		if (uses.includes('/checkout')) steps.push({ kind: 'checkout' });
		else if (uses.includes('.github/actions/setup-nodejs')) {
			const w = st.with ?? {};
			const val = (k, d) => (w[k] === undefined ? d : String(interpolate(String(w[k]), sctx, status) ?? ''));
			steps.push({ kind: 'setup', nodeVersion: val('node-version', '26.5.1'), install: val('install-command', 'pnpm install --frozen-lockfile'), build: val('build-command', 'pnpm build') });
		} else if (uses) steps.push({ kind: 'skip', name: st.name ?? uses, why: `external action ${uses.split('@')[0]}` });
		else if (st.run) {
			let cmd;
			try { cmd = interpolate(String(st.run), sctx, status); } catch (e) { cmd = String(st.run); }
			const stepEnv = {};
			for (const [k, v] of Object.entries(st.env ?? {})) { try { stepEnv[k] = String(interpolate(String(v), sctx, status) ?? ''); } catch { stepEnv[k] = ''; } }
			if (REPORTING.some((re) => re.test(cmd))) steps.push({ kind: 'skip', name: st.name ?? 'run', why: 'reporting only', cmd });
			else steps.push({ kind: 'run', name: st.name ?? 'run', cmd, env: stepEnv });
		}
	}
	return { env, steps };
}

const workflowCache = new Map();
function loadWorkflowFile(rel) {
	if (!workflowCache.has(rel)) {
		const doc = YAML.parse(readFileSync(join(REPO, rel.replace(/^\.\//, '')), 'utf8'));
		workflowCache.set(rel, { file: rel.split('/').pop(), name: doc.name, on: normalizeOn(doc.on ?? doc[true] ?? {}), env: doc.env ?? {}, jobs: doc.jobs ?? {} });
	}
	return workflowCache.get(rel);
}

/** Evaluate the jobs of one workflow in dependency order. Reusable local workflows are
 *  expanded (children), matrices are expanded, and each running job gets an execution plan. */
export function evaluateJobs(wf, pr, event, { vars = {}, secrets = {}, inputs = {}, depth = 0 } = {}) {
	const github = githubContext(pr, event);
	const results = {};
	const pending = new Map(Object.entries(wf.jobs));
	let guard = 0;
	while (pending.size && guard++ < 500) {
		for (const [id, job] of pending) {
			const needs = [].concat(job.needs ?? []);
			if (!needs.every((n) => results[n])) continue;
			pending.delete(id);
			const needsCtx = Object.fromEntries(needs.map((n) => [n, { result: results[n].result, outputs: results[n].outputs }]));
			const ctx = { github, needs: needsCtx, vars, secrets, inputs, env: {}, matrix: {}, steps: {}, runner: { os: 'Linux', arch: 'X64' } };
			const allOk = needs.every((n) => results[n].result === 'success');
			const status = {
				success: () => allOk,
				failure: () => needs.some((n) => results[n].result === 'failure'),
				always: () => true,
				cancelled: () => false,
			};
			const usesStatusFn = /\b(always|failure|cancelled|success)\s*\(/.test(String(job.if ?? ''));
			let runs, why;
			try {
				if (!usesStatusFn && !allOk) { runs = false; why = 'a needed job did not succeed'; }
				else { runs = evaluateIf(job.if, ctx, status); why = job.if ? `if: ${String(job.if).replace(/\s+/g, ' ').trim()}` : 'no condition'; }
			} catch (e) {
				runs = null; why = `could not evaluate if: ${e.message}`;
			}
			const outputs = {};
			let children = null;
			let instances = [];
			const stepCtx = { ...ctx, steps: runs ? computeStepOutputs(job, pr) : {} };
			if (runs) {
				for (const [k, v] of Object.entries(job.outputs ?? {})) {
					// GitHub stores job outputs as strings (true -> 'true', null -> '')
					try { const val = interpolate(String(v), stepCtx, status); outputs[k] = val === null || val === undefined ? '' : typeof val === 'object' ? JSON.stringify(val) : String(val); } catch { outputs[k] = ''; }
				}
				if (String(job.uses ?? '').startsWith('./.github/workflows/') && depth < 3) {
					const callee = loadWorkflowFile(job.uses);
					const declared = callee.on.workflow_call?.inputs ?? {};
					const calleeInputs = Object.fromEntries(Object.entries(declared).map(([k, d]) => [k, d?.default ?? '']));
					for (const [k, v] of Object.entries(job.with ?? {})) {
						try { const val = interpolate(String(v), ctx, status); calleeInputs[k] = val === null || val === undefined ? '' : val; } catch { calleeInputs[k] = ''; }
					}
					children = evaluateJobs(callee, pr, event, { vars, secrets, inputs: calleeInputs, depth: depth + 1 });
				} else if (!job.uses) {
					instances = matrixCombos(job.strategy, stepCtx, status).map((matrix) => {
						const mctx = { ...stepCtx, matrix };
						let name = job.name ?? id;
						try { name = String(interpolate(String(name), mctx, status)); } catch { /* keep template */ }
						return { name, matrix, dynamicMatrix: !!matrix.__dynamic, timeoutMinutes: job['timeout-minutes'] ?? 360, plan: jobPlan(job, mctx, status, wf.env ?? {}) };
					});
				}
			}
			results[id] = {
				id,
				name: job.name ?? id,
				result: runs === null ? 'unknown' : runs ? 'success' : 'skipped',
				why,
				calls: job.uses,
				outputs,
				children,
				instances,
			};
		}
	}
	return results;
}

/** n8n's own size, owner and required-team logic for a PR. */
export function prGates(pr) {
	const files = new Set(pr.files.map((f) => f.filename));
	const owners = n8n.owners.parseOwnersFile(join(REPO, 'OWNERS'));
	const nonTestAdditions = n8n.size.countFilteredAdditions(pr.files, n8n.size.EXCLUDE_PATTERNS);
	return {
		size: { nonTestAdditions, limit: n8n.size.SIZE_LIMIT, wouldFail: nonTestAdditions > n8n.size.SIZE_LIMIT },
		ownership: Object.fromEntries([...n8n.owners.assignOwnership(files, owners)].map(([t, fs]) => [t, [...fs]])),
		requiredTeams: Object.fromEntries([...n8n.owners.resolveRequiredTeams(files, owners)]),
	};
}

/** Full as-is evaluation of one PR event. */
export function modelPrEvent(pr, event = { name: 'pull_request', action: 'opened' }, opts = {}) {
	const workflows = loadWorkflows();
	const fired = [];
	for (const name of ['pull_request', 'pull_request_target']) {
		for (const t of triggeredWorkflows(workflows, pr, { ...event, name })) {
			fired.push({ file: t.workflow.file, workflow: t.workflow.name, event: name, fires: t.fires, reason: t.reason,
				jobs: t.fires ? evaluateJobs(t.workflow, pr, { ...event, name }, opts) : {} });
		}
	}
	return { pr: { number: pr.number, author: pr.author, files: pr.files.length }, gates: prGates(pr), workflows: fired };
}
