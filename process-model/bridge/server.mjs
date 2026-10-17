// Claude bridge: POST /complete {system, prompt, model?, effort?} -> {output, model, usage}
// Answers with headless Claude Code (`claude -p`) authenticated by CLAUDE_CODE_OAUTH_TOKEN (Claude subscription),
// so n8n workflows can use the subscription instead of an API key. No tools, no MCP, no project settings.
// Reachable only inside the compose network (no published port).
import { spawn } from 'node:child_process';
import http from 'node:http';

const MAX_PARALLEL = Number(process.env.BRIDGE_PARALLEL ?? 3);
let running = 0;
const waiting = [];
const slot = () => (running < MAX_PARALLEL ? (running++, Promise.resolve()) : new Promise((r) => waiting.push(r)));
const release = () => { const next = waiting.shift(); if (next) next(); else running--; };

function claude({ system, prompt, model = 'claude-opus-5-5', effort = 'low' }) {
	return new Promise((resolve) => {
		const args = ['-p', '--model', model, '--effort', effort, '--tools', '', '--strict-mcp-config', '--setting-sources', '', '--no-session-persistence', '--output-format', 'json'];
		if (system) args.push('--system-prompt', system);
		const p = spawn('claude', args, { cwd: '/work', stdio: ['pipe', 'pipe', 'pipe'] });
		let out = '', err = '';
		p.stdout.on('data', (d) => { out += d; });
		p.stderr.on('data', (d) => { err += d; });
		p.on('close', (code) => { try { resolve(JSON.parse(out)); } catch { resolve({ is_error: true, result: `exit ${code}: ${(err || out).slice(-500)}` }); } });
		p.stdin.end(prompt ?? '');
	});
}

http.createServer(async (req, res) => {
	const reply = (s, b) => { res.writeHead(s, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(b)); };
	if (req.method === 'GET' && req.url === '/health') return reply(200, { ok: true, token: Boolean(process.env.CLAUDE_CODE_OAUTH_TOKEN), running, waiting: waiting.length });
	if (req.method !== 'POST' || req.url !== '/complete') return reply(404, { error: 'not found' });
	let raw = '';
	for await (const c of req) raw += c;
	let body;
	try { body = JSON.parse(raw); } catch { return reply(400, { error: 'invalid JSON' }); }
	await slot();
	try {
		const r = await claude(body);
		if (r.is_error) return reply(502, { error: String(r.result).slice(0, 1000) });
		const m = Object.values(r.modelUsage ?? {})[0] ?? {};
		reply(200, { output: r.result, model: body.model ?? 'claude-opus-5-5', via: 'subscription',
			usage: { in: m.inputTokens ?? 0, out: m.outputTokens ?? 0, cacheRead: m.cacheReadInputTokens ?? 0, cacheWrite: m.cacheCreationInputTokens ?? 0, listUsd: r.total_cost_usd ?? 0 } });
	} finally { release(); }
}).listen(8092, '0.0.0.0', () => console.log('claude bridge on :8092 (compose network only)'));
