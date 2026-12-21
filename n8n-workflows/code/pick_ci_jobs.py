# Pick CI jobs (cap)
# Chooses which of the locally runnable CI jobs to run, so that one check ends in a known time.
# Input: one item {request, pr, files, plan, trail} from "PR + plan".
#   request: {pr, maxJobs?, budgetMinutes?, jobTimeoutMinutes?, onlyJobs?}
#   plan: answer of the process model, {sha, executable: [jobs], notLocal: [{key, reason}]}
# Output: the same item with plan replaced by ci_selection = {sha, jobs (to run), selected, skipped, notLocal, ...}.
# Every job that the CI plan names but that does not run here is listed with a reason.
item = _items[0]["json"]
request = item.get("request") or {}
plan = item.get("plan") or {}
files = [f.get("filename", "") for f in item.get("files") or []]


def number(value, default, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(low, min(high, int(value)))


max_jobs = number(request.get("maxJobs"), 6, 0, 30)
budget = number(request.get("budgetMinutes"), 40, 1, 240)
job_timeout = number(request.get("jobTimeoutMinutes"), 25, 1, 120)
only = [str(x) for x in (request.get("onlyJobs") or []) if str(x)]


def commands(job):
    parts = []
    for st in (job.get("plan") or {}).get("steps") or []:
        if st.get("kind") in ("run", "setup"):
            parts.append(" ".join(str(st.get(k) or "") for k in ("cmd", "install", "build")))
    return "\n".join(parts)


def has_word(text, word):
    # True if `word` starts a word in `text` (like the regex \bword): "test:unit" yes, "latest" no.
    start = text.find(word)
    while start >= 0:
        if start == 0 or not (text[start - 1].isalnum() or text[start - 1] == "_"):
            return True
        start = text.find(word, start + 1)
    return False


def is_frontend(path):
    return path.startswith("packages/frontend/") or path.startswith("packages/extensions/") or (
        path.startswith("packages/modules/") and "/frontend/" in path)


changed_frontend = any(is_frontend(f) for f in files)
changed_cli = any(f.startswith("packages/cli/") for f in files)
changed_nodes = any(f.startswith("packages/nodes-base/") for f in files)
changed_other_backend = any(
    f.startswith("packages/") and not is_frontend(f) and not f.startswith("packages/cli/")
    and not f.startswith("packages/nodes-base/") for f in files)
changed_backend = changed_cli or changed_nodes or changed_other_backend

STATIC = {"Typecheck": 4, "Format check": 1, "validate": 1, "Static Analysis": 3, "Unused Dependencies": 4}


def classify(job):
    # Returns (priority, estimated minutes, why, block reason). Lower priority runs first.
    name = job.get("name", "")
    text = commands(job)
    if "Write-Host" in text or "$LASTEXITCODE" in text:
        return 9, 0, "", "needs a Windows runner"
    if name.endswith("Install & Build"):
        return 0, 4, "installs and builds; the other jobs reuse it", None
    short = name.split(" / ")[-1]
    if short == "Typecheck":
        return 1, STATIC[short], "typecheck of the whole repo", None
    if short in STATIC:
        return 2, STATIC[short], "static check", None
    if "Lint" in name:
        frontend_lint = "Frontend" in name
        relevant = changed_frontend if frontend_lint else changed_backend
        return (2 if relevant else 3), 6, ("lint of changed area" if relevant else "lint of unchanged area"), None
    if has_word(text, "test"):
        scoped = ":changed" in text or "test:changed" in text
        if scoped:
            if "--filter=n8n-nodes-base" in text:
                relevant = changed_nodes
            elif "--filter=n8n " in text or text.rstrip().endswith("--filter=n8n"):
                relevant = changed_cli
            elif "frontend" in text:
                relevant = changed_frontend
            else:
                relevant = True
            if not relevant:
                return 3, 4, "tests of unchanged area", None
            if "integration" in text:
                return 2, 6, "integration tests for changed files", None
            return 1, 4, "unit tests for changed files", None
        if "Backend Unit" in name and changed_other_backend:
            return 1, 30, "only job that runs the unit tests of the changed packages", None
        return 3, 30, "full test suite", None
    return 3, 8, "other job", None


candidates, skipped = [], []
for job in plan.get("executable") or []:
    prio, est, why, block = classify(job)
    entry = {"key": job.get("key"), "name": job.get("name"), "estMinutes": est, "why": why}
    if block:
        skipped.append({**entry, "reason": block})
    elif only and not any(o in job.get("name", "") for o in only):
        skipped.append({**entry, "reason": "not in onlyJobs (dry run)"})
    else:
        candidates.append((prio, est, job.get("name", ""), job, entry))

candidates.sort(key=lambda c: (c[0], c[1], c[2]))
chosen, spent = [], 0
for prio, est, name, job, entry in candidates:
    if len(chosen) >= max_jobs:
        skipped.append({**entry, "reason": f"over the job cap ({max_jobs} jobs)"})
    elif spent + est > budget:
        skipped.append({**entry, "reason": f"over the time budget ({budget} min)"})
    else:
        chosen.append((job, entry))
        spent += est

# Watchdog: the first step of each job starts a background timer. At the limit it kills every process in the
# job container except PID 1 (the job script). The running step then exits with 137, the script stops, and the
# container ends. So a timed-out job never keeps running next to the next job in the same checkout.
# The executor's own limit (it only kills the `docker run` client) is set 3 min later, as a backstop.
WATCHDOG_GRACE = 3

# Toolchain: the runner image has one Node and one pnpm (today's CI defaults). An older PR can pin other versions.
# The toolchain step finds the pins in the checkout (PIN_JS: setup-nodejs action input default, .nvmrc, .node-version,
# package.json volta/engines, the job's workflow file, then the CI plan), logs the source, and downloads the pinned
# Node (nodejs.org) and pnpm (npm) into /tmp of the job container when they differ from the image.
# Then (jobs with a setup step only) PREP_JS replays the local bash steps of the checkout's setup-nodejs composite
# action that come before its install step (for example a step that edits package.json). Steps that need GitHub
# context are skipped; a failing replayed step is logged and ignored. Later steps load /tmp/ci-env.sh first.
PIN_JS = [
    '// Finds the Node version that the checkout pins, in this order, and prints "version|pnpm|source".',
    "import fs from 'node:fs';",
    "const read = (f) => { try { return fs.readFileSync(f, 'utf8'); } catch { return ''; } };",
    "const exact = (v) => (String(v ?? '').trim().replace(/^v/, '').match(/^\\d+\\.\\d+\\.\\d+$/) ?? [])[0];",
    'const [workflow, planNode] = process.argv.slice(2);',
    'const found = [];',
    'let input = false;',
    "for (const line of read('.github/actions/setup-nodejs/action.yml').split('\\n')) {",
    '  const key = line.match(/^  ([\\w-]+):\\s*$/);',
    '  if (key) input = /node/i.test(key[1]) && /version/i.test(key[1]);',
    '  if (/^\\S/.test(line)) input = false;',
    '  const d = input && line.match(/^\\s+default:\\s*[\'"]?([^\'"\\s#]+)/);',
    "  if (d && exact(d[1])) { found.push([exact(d[1]), '.github/actions/setup-nodejs/action.yml (input default)']); break; }",
    '}',
    "for (const f of ['.nvmrc', '.node-version']) if (exact(read(f))) found.push([exact(read(f)), f]);",
    'let pkg = {};',
    "try { pkg = JSON.parse(read('package.json')); } catch {}",
    "if (exact(pkg.volta?.node)) found.push([exact(pkg.volta.node), 'package.json volta.node']);",
    "if (exact(pkg.engines?.node)) found.push([exact(pkg.engines.node), 'package.json engines.node']);",
    'if (workflow) {',
    '  const m = read(`.github/workflows/${workflow}`).match(/node-version:\\s*[\'"]?(\\d+\\.\\d+\\.\\d+)/);',
    '  if (m) found.push([m[1], `.github/workflows/${workflow}`]);',
    '}',
    "if (exact(planNode)) found.push([exact(planNode), 'CI plan (current workflow files)']);",
    "const [version, source] = found[0] ?? ['', 'none'];",
    "const pnpm = (String(pkg.packageManager ?? '').match(/^pnpm@(\\d+\\.\\d+\\.\\d+)/) ?? [])[1] ?? '';",
    "console.log([version, pnpm, source].join('|'));",
]
PREP_JS = [
    "// Replays the local bash steps of the checkout's setup composite action that come before its install step",
    '// (for example a step that edits package.json). Prints a bash script. Steps that need GitHub context are skipped.',
    "import fs from 'node:fs';",
    "let text = '';",
    "try { text = fs.readFileSync('.github/actions/setup-nodejs/action.yml', 'utf8'); } catch {}",
    "const node = process.argv[2] ?? '';",
    'const inputs = {}, steps = [];',
    "let section = '', input = null, step = null, block = null, inEnv = false;",
    "for (const raw of text.split('\\n')) {",
    '  if (block) {',
    "    if (raw.trim() === '' || raw.startsWith(block.indent)) { block.lines.push(raw.slice(block.indent.length)); continue; }",
    '    block = null;',
    '  }',
    "  if (/^\\S/.test(raw)) { section = raw.replace(/:.*$/, ''); continue; }",
    "  if (section === 'inputs') {",
    '    const k = raw.match(/^  ([\\w-]+):\\s*$/);',
    '    if (k) { input = k[1]; continue; }',
    '    const d = raw.match(/^\\s+default:\\s*(.*)$/);',
    '    if (d && input) inputs[input] = d[1].trim().replace(/^[\'"]|[\'"]$/g, \'\');',
    '    continue;',
    '  }',
    "  if (section !== 'runs') continue;",
    '  let line = raw;',
    '  const item = raw.match(/^    - (.*)$/);',
    "  if (item) { step = { env: {} }; steps.push(step); inEnv = false; line = '      ' + item[1]; }",
    '  if (!step) continue;',
    '  const kv = line.match(/^      ([\\w-]+):\\s*(.*)$/);',
    '  if (kv) {',
    "    inEnv = kv[1] === 'env';",
    '    if (inEnv) continue;',
    "    if (/^[|>][-+]?$/.test(kv[2])) { step[kv[1]] = ''; block = { key: kv[1], lines: [], indent: '        ' }; step[kv[1]] = block; }",
    '    else step[kv[1]] = kv[2].replace(/^[\'"]|[\'"]$/g, \'\');',
    '    continue;',
    '  }',
    '  const ev = inEnv && line.match(/^        ([\\w-]+):\\s*(.*)$/);',
    '  if (ev) step.env[ev[1]] = ev[2].replace(/^[\'"]|[\'"]$/g, \'\');',
    '}',
    "if (node) inputs['node-version'] = node;",
    "const value = (k) => JSON.stringify(inputs[k] ?? '');",
    'const subst = (s) => String(s)',
    "  .replace(/\\$\\{\\{\\s*inputs\\.([\\w-]+)\\s*\\}\\}/g, (_, k) => inputs[k] ?? '')",
    "  .replace(/\\$\\{\\{\\s*runner\\.os\\s*\\}\\}/g, 'Linux').replace(/\\$\\{\\{\\s*runner\\.arch\\s*\\}\\}/g, 'X64');",
    'function condition(expr) {',
    "  let e = String(expr).replace(/^\\$\\{\\{\\s*|\\s*\\}\\}$/g, '');",
    '  e = e.replace(/inputs\\.([\\w-]+)/g, (_, k) => value(k)).replace(/runner\\.os/g, "\'Linux\'").replace(/runner\\.arch/g, "\'X64\'");',
    '  if (/\\b[a-z_]+\\.[\\w-]+/i.test(e.replace(/\'[^\']*\'|"[^"]*"/g, \'\'))) return null;',
    "  e = e.replace(/==/g, '===').replace(/!=/g, '!==').replace(/!====/g, '!==');",
    '  try {',
    "    return Boolean(Function('startsWith', 'endsWith', 'contains', `return (${e});`)(",
    '      (a, b) => String(a).toLowerCase().startsWith(String(b).toLowerCase()),',
    '      (a, b) => String(a).toLowerCase().endsWith(String(b).toLowerCase()),',
    '      (a, b) => String(a).toLowerCase().includes(String(b).toLowerCase())));',
    '  } catch { return null; }',
    '}',
    "const q = (s) => `'${String(s).replace(/'/g, `'\\\\''`)}'`;",
    'const out = [];',
    'for (const [i, s] of steps.entries()) {',
    "  const run = typeof s.run === 'object' ? s.run.lines.join('\\n') : s.run;",
    '  if (/install-command/.test(JSON.stringify({ run, env: s.env }))) break; // the install step itself',
    '  if (!run || s.uses) continue;',
    '  const name = s.name ?? `step ${i}`;',
    '  const cond = s.if === undefined ? true : condition(s.if);',
    '  if (cond === false) continue;',
    '  const body = subst(run);',
    '  const env = Object.entries(s.env).map(([k, v]) => [k, subst(v)]);',
    '  if (cond === null || /\\$\\{\\{/.test(body) || env.some(([, v]) => /\\$\\{\\{/.test(v))) {',
    '    out.push(`echo ${q(`::prep:: skipped (needs GitHub context): ${name}`)}`);',
    '    continue;',
    '  }',
    "  fs.writeFileSync(`/tmp/ci-prep-${i}.sh`, body + '\\n');",
    '  out.push(`echo ${q(`::prep:: ${name}`)}`);',
    "  out.push(`env ${env.map(([k, v]) => `${k}=${q(v)}`).join(' ')} bash -e /tmp/ci-prep-${i}.sh || echo ${q(`::prep:: failed (ignored): ${name}`)}`);",
    '}',
    "console.log(out.join('\\n'));",
]


def safe_arg(value):
    return "".join(ch for ch in str(value or "") if ch.isalnum() or ch in "._-")


def toolchain_cmd(workflow, plan_node, prep):
    lines = ["cat > /tmp/ci-pin.mjs <<'CI_PIN_EOF'"] + PIN_JS + ["CI_PIN_EOF"]
    lines += [
        f"IFS='|' read -r want_node want_pnpm pin_source <<< \"$(node /tmp/ci-pin.mjs '{safe_arg(workflow)}' '{safe_arg(plan_node)}')\"",
        "have_node=$(node -p process.versions.node)",
        "have_pnpm=$(node -p \"require('$(npm root -g)/pnpm/package.json').version\" 2>/dev/null || true)",
        "arch=$(uname -m | sed 's/x86_64/x64/;s/aarch64/arm64/')",
        ": > /tmp/ci-env.sh",
        ": > /tmp/ci-toolchain-note",
        "echo \"toolchain: node pin ${want_node:-none} from $pin_source\"",
        "if [ -z \"$want_node\" ]; then",
        "  echo \"::toolchain:: node pin not found in the checkout; used the image's node $have_node\" > /tmp/ci-toolchain-note",
        "elif [ \"$want_node\" != \"$have_node\" ]; then",
        "  curl -fsSL \"https://nodejs.org/dist/v$want_node/node-v$want_node-linux-$arch.tar.gz\" | tar -xz -C /tmp",
        "  echo \"export PATH=/tmp/node-v$want_node-linux-$arch/bin:\\$PATH\" >> /tmp/ci-env.sh",
        "fi",
        ". /tmp/ci-env.sh",
        "if [ -n \"$want_pnpm\" ] && [ \"$want_pnpm\" != \"$have_pnpm\" ]; then",
        "  echo \"toolchain: pnpm $want_pnpm pinned by packageManager (image: $have_pnpm)\"",
        "  npm install -g --silent --prefix /tmp/pnpm-$want_pnpm pnpm@$want_pnpm",
        "  echo \"export PATH=/tmp/pnpm-$want_pnpm/bin:\\$PATH\" >> /tmp/ci-env.sh",
        "fi",
        ". /tmp/ci-env.sh",
        "echo \"toolchain: node $(node -v), pnpm $(pnpm --version)\"",
    ]
    if prep:
        lines += ["cat > /tmp/ci-prep.mjs <<'CI_PREP_EOF'"] + PREP_JS + ["CI_PREP_EOF",
                  "node /tmp/ci-prep.mjs \"$want_node\" > /tmp/ci-prep.sh", "bash /tmp/ci-prep.sh"]
    return "\n".join(lines)


LOAD_ENV = "[ ! -f /tmp/ci-env.sh ] || . /tmp/ci-env.sh"


def with_toolchain(step):
    if step.get("kind") == "run":
        return {**step, "cmd": LOAD_ENV + "\n" + str(step.get("cmd") or "")}
    if step.get("kind") == "setup":
        # On failure, print the toolchain note (for example "node pin not found") at the end of the log.
        new = dict(step)
        for field in ("install", "build"):
            if step.get(field):
                new[field] = ("{ " + LOAD_ENV + "; } && { " + step.get(field)
                              + " || { rc=$?; cat /tmp/ci-toolchain-note 2>/dev/null; exit $rc; }; }")
        return new
    return step

jobs, wait_minutes = [], 10
for job, entry in chosen:
    capped = min(job.get("timeoutMinutes") or job_timeout, job_timeout)
    plan_in = job.get("plan") or {}
    steps = plan_in.get("steps") or []
    watchdog = {"kind": "run", "name": "watchdog", "env": {},
                "cmd": f"(sleep {capped * 60}; echo '::watchdog:: job time limit reached ({capped} min)'; kill -KILL -1) &"}
    setup = [st for st in steps if st.get("kind") == "setup"]
    plan_node = setup[0].get("nodeVersion") if setup else ""
    toolchain = {"kind": "run", "name": "toolchain (pinned Node and pnpm)", "env": {},
                 "cmd": toolchain_cmd(job.get("workflow"), plan_node, bool(setup))}
    jobs.append({"key": job.get("key"), "workflow": job.get("workflow"), "name": job.get("name"),
                 "timeoutMinutes": capped + WATCHDOG_GRACE,
                 "plan": {**plan_in, "steps": [watchdog, toolchain] + [with_toolchain(st) for st in steps]}})
    entry["timeoutMinutes"] = capped
    entry["skippedSteps"] = len([st for st in steps if st.get("kind") == "skip"])
    wait_minutes += capped + WATCHDOG_GRACE

selection = {
    "sha": plan.get("sha"),
    "jobs": jobs,
    "selected": [entry for job, entry in chosen],
    "skipped": skipped,
    "notLocal": plan.get("notLocal") or [],
    "plannedTotal": len(plan.get("executable") or []) + len(plan.get("notLocal") or []),
    "estMinutes": spent,
    "limits": {"maxJobs": max_jobs, "budgetMinutes": budget, "jobTimeoutMinutes": job_timeout, "onlyJobs": only},
    # Poll every 30 s. Wait at least as long as all job limits together (+10 min for the checkout),
    # so the workflow never stops while its run still goes on.
    "maxPolls": int(wait_minutes * 2),
}
out = {k: v for k, v in item.items() if k != "plan"}
out["ci_selection"] = selection
return [{"json": out}]
