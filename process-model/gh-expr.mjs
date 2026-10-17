// Minimal evaluator for GitHub Actions expressions (${{ ... }}).
// Supports: literals, property paths incl. `a.*.b` object filters and `a['b']`,
// == != < <= > >= && || !, parentheses, and the built-in functions used in n8n's workflows.
// Unknown context values evaluate to null, like on GitHub.

const FUNCS = {
	contains: (hay, needle) =>
		Array.isArray(hay)
			? hay.some((v) => String(v).toLowerCase() === String(needle).toLowerCase())
			: String(hay ?? '').toLowerCase().includes(String(needle ?? '').toLowerCase()),
	startsWith: (s, p) => String(s ?? '').toLowerCase().startsWith(String(p ?? '').toLowerCase()),
	endsWith: (s, p) => String(s ?? '').toLowerCase().endsWith(String(p ?? '').toLowerCase()),
	format: (f, ...args) => String(f).replace(/\{(\d+)\}/g, (_, i) => String(args[i] ?? '')),
	join: (a, sep = ',') => (Array.isArray(a) ? a.join(sep) : String(a ?? '')),
	toJSON: (v) => JSON.stringify(v),
	fromJSON: (s) => {
		try {
			return JSON.parse(s);
		} catch {
			return null;
		}
	},
	hashFiles: () => '',
};

function tokenize(src) {
	const tokens = [];
	let i = 0;
	while (i < src.length) {
		const c = src[i];
		if (/\s/.test(c)) { i++; continue; }
		if (c === "'") {
			let j = i + 1, s = '';
			while (j < src.length) {
				if (src[j] === "'" && src[j + 1] === "'") { s += "'"; j += 2; continue; }
				if (src[j] === "'") break;
				s += src[j++];
			}
			tokens.push({ t: 'str', v: s }); i = j + 1; continue;
		}
		const two = src.slice(i, i + 2);
		if (['==', '!=', '<=', '>=', '&&', '||'].includes(two)) { tokens.push({ t: 'op', v: two }); i += 2; continue; }
		if ('!<>()[],.*'.includes(c)) { tokens.push({ t: 'op', v: c }); i++; continue; }
		const num = src.slice(i).match(/^-?\d+(\.\d+)?/);
		if (num) { tokens.push({ t: 'num', v: Number(num[0]) }); i += num[0].length; continue; }
		const id = src.slice(i).match(/^[A-Za-z_][A-Za-z0-9_-]*/);
		if (id) { tokens.push({ t: 'id', v: id[0] }); i += id[0].length; continue; }
		throw new Error(`Unexpected character '${c}' in expression: ${src}`);
	}
	return tokens;
}

export function evaluate(expr, ctx, statusFns = {}) {
	const tokens = tokenize(expr);
	let p = 0;
	const peek = () => tokens[p];
	const eat = (v) => {
		const tk = tokens[p];
		if (!tk || (v && tk.v !== v)) throw new Error(`Expected '${v}' in: ${expr}`);
		p++;
		return tk;
	};
	const truthy = (v) => !(v === null || v === undefined || v === false || v === 0 || v === '' || Number.isNaN(v));
	const loose = (a, b) => {
		if (typeof a === 'string' && typeof b === 'string') return a.toLowerCase() === b.toLowerCase();
		if (a === null || a === undefined) return b === null || b === undefined || b === '' || b === false || b === 0;
		if (b === null || b === undefined) return a === '' || a === false || a === 0;
		if (typeof a === 'boolean' || typeof b === 'boolean' || typeof a === 'number' || typeof b === 'number') return Number(a) === Number(b);
		return a === b;
	};

	function parseOr() {
		let left = parseAnd();
		while (peek()?.v === '||') { eat(); const right = parseAnd(); left = truthy(left) ? left : right; }
		return left;
	}
	function parseAnd() {
		let left = parseCmp();
		while (peek()?.v === '&&') { eat(); const right = parseCmp(); left = truthy(left) ? right : left; }
		return left;
	}
	function parseCmp() {
		let left = parseUnary();
		while (['==', '!=', '<', '<=', '>', '>='].includes(peek()?.v)) {
			const op = eat().v; const right = parseUnary();
			left = op === '==' ? loose(left, right) : op === '!=' ? !loose(left, right)
				: op === '<' ? left < right : op === '<=' ? left <= right : op === '>' ? left > right : left >= right;
		}
		return left;
	}
	function parseUnary() {
		if (peek()?.v === '!') { eat(); return !truthy(parseUnary()); }
		return parsePostfix(parsePrimary());
	}
	function parsePrimary() {
		const tk = eat();
		if (tk.t === 'str' || tk.t === 'num') return tk.v;
		if (tk.v === '(') { const v = parseOr(); eat(')'); return v; }
		if (tk.t === 'id') {
			if (tk.v === 'true') return true;
			if (tk.v === 'false') return false;
			if (tk.v === 'null') return null;
			if (peek()?.v === '(') {
				eat('(');
				const args = [];
				while (peek()?.v !== ')') { args.push(parseOr()); if (peek()?.v === ',') eat(','); }
				eat(')');
				const name = tk.v;
				if (name in statusFns) return statusFns[name]();
				if (name in FUNCS) return FUNCS[name](...args);
				throw new Error(`Unknown function ${name}()`);
			}
			return ctx[tk.v] ?? null;
		}
		throw new Error(`Unexpected token '${tk.v}' in: ${expr}`);
	}
	function parsePostfix(value) {
		for (;;) {
			const tk = peek();
			if (tk?.v === '.') {
				eat('.');
				if (peek()?.v === '*') {
					eat('*');
					value = Array.isArray(value) ? value : value && typeof value === 'object' ? Object.values(value) : [];
					value = { __filter: value };
					continue;
				}
				const key = eat().v;
				value = value?.__filter ? value.__filter.map((x) => x?.[key] ?? null) : value?.[key] ?? null;
			} else if (tk?.v === '[') {
				eat('['); const key = parseOr(); eat(']');
				value = value?.[key] ?? null;
			} else break;
		}
		return value?.__filter ?? value;
	}

	const result = parseOr();
	if (p !== tokens.length) throw new Error(`Trailing tokens in: ${expr}`);
	return result;
}

/** Evaluate an `if:` value (string or boolean), with or without ${{ }}. */
export function evaluateIf(cond, ctx, statusFns) {
	if (cond === undefined || cond === null) return true;
	if (typeof cond === 'boolean') return cond;
	const inner = String(cond).trim().replace(/^\$\{\{\s*/, '').replace(/\s*\}\}$/, '');
	const v = evaluate(inner, ctx, statusFns);
	return !(v === null || v === undefined || v === false || v === 0 || v === '');
}

/** Interpolate ${{ }} inside a string (used for job outputs). */
export function interpolate(str, ctx, statusFns) {
	if (typeof str !== 'string') return str;
	const whole = str.trim().match(/^\$\{\{([\s\S]*)\}\}$/);
	if (whole) return evaluate(whole[1].trim(), ctx, statusFns);
	return str.replace(/\$\{\{([\s\S]*?)\}\}/g, (_, e) => String(evaluate(e.trim(), ctx, statusFns) ?? ''));
}
