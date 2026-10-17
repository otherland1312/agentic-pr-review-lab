#!/usr/bin/env python3
"""attr-service: runs OUR frozen bug attribution v3 on one fix PR of n8n-io/n8n, for the n8n workflow "Bug attribution".

    docker compose up -d attr-service          (compose network only: http://attr-service:8093)
    python3 attr_service.py [--host 127.0.0.1] [--port 8093]   (outside the container, for local checks)

API (JSON):
  POST /attribute      {"fix_pr": 25146, "mode": "auto|replay|run", "operator_W": 0.41}  -> 202 {"id", "status"}
  GET  /attribute/<id> -> the job: status, cost_usd, answer {origin_pr | null, stage, confidence, evidence}
  GET  /health         -> {"ok", "busy", "quota"}
Modes: replay = the stored answer of an earlier frozen v3 run (no model call, $0); run = a fresh v3 run;
auto (default) = replay when a complete stored answer exists, else run.
A fresh run imports judge_v3 / agent_p3 / cascade_v3 unchanged and drives them like silver_run.py / check_attr.py:
judge runs 1-2 (run 3 only if unsettled) -> agent if the judge abstains -> trigger hunt if the judge's pick is an old
writer -> cascade_v3.final(). The attr-judge folder is read only. Result files go to attr-service/results/
(results-*-n8nflow-<job>-*.jsonl); that folder also holds symlinks to the stored result files, and C.HERE points to it.
Gates (fresh runs only): quota W (quota.py), one job at a time, cost cap $3 per fix. The cap is checked before each
stage only; a stage is not stopped while it runs (the highest agent cost seen is $1.80).
Model calls go through the `claude` CLI on the subscription login (OAuth); API-key variables are removed at start."""
import argparse
import datetime as dt
import glob
import random
import importlib.util
import json
import os
import re
import sys
import threading
import time
import traceback
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Subscription only: the frozen code calls `claude -p`; without these variables the CLI uses the OAuth login.
for _k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX"):
    os.environ.pop(_k, None)

ROOT = os.environ.get("PROJECT_ROOT", "<PROJECT_ROOT>") + "/"
ATTR = ROOT + "research/2026-10-04-phase2/v3/attr-judge/"
QUOTA_PY = ROOT + "research/2026-10-04-phase2/v3/mas-exec/quota.py"
JOBS = os.path.dirname(os.path.abspath(__file__)) + "/jobs/"
RESULTS = os.path.dirname(os.path.abspath(__file__)) + "/results/"
sys.path.insert(0, ATTR)
import judge_v3 as J  # noqa: E402  (frozen; also patches pool.changed_files, as in every v3 process)
import agent_p3 as A  # noqa: E402
import cascade_v3 as C  # noqa: E402
from harness import fix_commit, git  # noqa: E402

CAP_USD = 3.00
# Reserve per stage = the largest cost seen in all stored v3 results (judge run 0.14, agent 1.80), rounded up.
RESERVE = {"judge": 0.20, "agent": 2.00, "hunt": 2.00}
RESET = dt.datetime(2026, 10, 15, 17, 0, tzinfo=dt.timezone.utc)  # weekly quota reset: Thu 15 Oct 19:00 Berlin
STALE_MIN = 30
STORED_SETS = ("holdout", "checkattr", "dev", "silver")  # earlier frozen v3 runs (own result files each)
STAGE = {"judge": "judge", "agent": "agent", "agent_medium_trigger": "agent", "hunt": "hunt"}


def use_results_dir(path=RESULTS):
    """Point the frozen cascade at a writable folder: symlinks to the stored (read-only) result files + own new files.
    An append to a stored file then fails, because its target is read only."""
    os.makedirs(path, exist_ok=True)
    for src in glob.glob(ATTR + "results-*.jsonl"):
        dst = path + os.path.basename(src)
        if not os.path.lexists(dst):
            os.symlink(src, dst)
    C.HERE = path


# ----------------------------------------------------------------------------- quota gate
def _quota_mod():
    spec = importlib.util.spec_from_file_location("quota_v3", QUOTA_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def quota_reading():
    try:
        n = _quota_mod().newest()
    except Exception:
        n = None
    if not n or n.get("W") is None:
        return None
    return {"W": n["W"], "status": n.get("status"), "age_min": round((time.time() - n["mtime"]) / 60, 1), "mtime": n["mtime"]}


def quota_gate(operator_w=None, now=None, reading=None):
    """-> (ok, info). Limit 0.93 before the weekly reset (owner decision, 15 Oct), 0.78 after.
    A reading taken after the last weekly reset is a lower limit for W (W only goes up until the next reset), also when
    it is old. Only a reading younger than 30 min counts alone; else the operator must give W. The operator's W can
    only raise W, never lower it."""
    now = now or dt.datetime.now(dt.timezone.utc)
    limit = 0.93 if now < RESET else 0.78   # owner 2026-10-15 11:40: "run now" (demo runs up to his 0.93 week limit)
    last_reset = RESET if now >= RESET else RESET - dt.timedelta(days=7)
    r = quota_reading() if reading is None else reading
    floor = r if r and dt.datetime.fromtimestamp(r["mtime"], dt.timezone.utc) >= last_reset else None
    fresh = floor if floor and floor["age_min"] <= STALE_MIN else None
    info = {"limit": limit, "reading": r, "reading_after_last_reset": bool(floor)}
    if not fresh and operator_w is None:
        return False, dict(info, reason=f"no quota reading younger than {STALE_MIN} min and no operator_W")
    ws = ([("reading", floor["W"])] if floor else []) + ([("operator", float(operator_w))] if operator_w is not None else [])
    src, w = max(ws, key=lambda x: x[1])
    info.update(W=w, source=src)
    if fresh and fresh.get("status") == "rejected":
        return False, dict(info, reason="quota status rejected")
    if w >= limit:
        return False, dict(info, reason=f"W {w:.2f} >= limit {limit:.2f} ({src})")
    return True, info


# ----------------------------------------------------------------------------- answer + evidence (from result files)
def _defect(raw):
    m = re.search(r"DEFECT\W*\s*(.+)", raw or "")
    return re.sub(r"[*_`]+", "", m.group(1)).strip()[:300] if m else None


def letters(row):
    """The judge's candidate letters -> PR numbers (same seeded shuffle as judge_v3.judge)."""
    order = list(row.get("pool") or [])
    random.Random(f"{row.get('fix')}-{row.get('run')}").shuffle(order)
    return dict(zip("ABCDEFGHIJ", order))


def with_prs(text, row):
    L = letters(row)
    text = re.sub(r"\b[Cc]andidates? ([A-J])\b", lambda m: f"PR #{L[m.group(1)]}" if m.group(1) in L else m.group(0), text or "")
    # a bare letter too, except "A" and "I" (English words)
    return re.sub(r"(?<![\w#'])([B-HJ])(?![\w'])", lambda m: f"PR #{L[m.group(1)]}" if m.group(1) in L else m.group(0), text)


def explain(name, fix, skipped=()):
    """The cascade's final answer for `fix` in result set `name` (cascade_v3.final, unchanged) + short evidence."""
    o, stage = C.final(name, "full").get(fix, (None, None))
    ja = C.judge_answers(name).get(fix) or {"origin": None, "runs": []}
    none = C._load(f"results-p3-{name}-judge-none-run1.jsonl").get(fix)
    hunt = C._load(f"results-p3-{name}-hunt-run1.jsonl").get(fix)
    runs = [{"run": r.get("run", i + 1), "origin": r.get("origin"), "confidence": r.get("confidence"),
             "accepted": bool(o) and stage == "judge" and r.get("origin") == o,
             "claimed": None if r.get("origin") else (r.get("trigger_claimed") or r.get("writer_claimed")),
             "rejected": sorted((r.get("reject_reasons") or {}).values())}
            for i, r in enumerate(ja["runs"])]
    ev = {"judge_runs": runs}
    if o and stage == "judge":
        agree = [r for r in ja["runs"] if r.get("origin") == o]
        best = next((r for r in agree if r.get("confidence") == "high"), agree[0])
        role = "trigger" if best.get("trigger") == o else "writer"
        ev.update(role=role, quote=best.get(f"{role}_quote"), reason=with_prs(_defect(best.get("raw")), best) or None)
        if "hunt" in skipped:
            ev["hunt_skipped"] = "the trigger hunt was due but was skipped by the cost cap; the judge's pick stands"
        conf = f"high ({len(agree)} of {len(runs)} judge runs name this PR)"
    elif o and stage == "hunt":
        ev.update(role="trigger", quote=hunt.get("trigger_quote"), replaced_writer=ja["origin"],
                  reason="the judge's pick wrote the code more than 90 days before the fix; the hunt found a later "
                         "change that made it fail (trigger checked by code)")
        conf = "validated trigger"
    elif o:
        role = "trigger" if none.get("trigger") == o else "writer"
        ev.update(role=role, quote=none.get(f"{role}_quote"), tools=none.get("tools"))
        conf = "high" if stage == "agent" else "medium, with a validated trigger"
    else:
        conf = None
        named = [r["origin"] for r in runs if r["origin"]]
        top = max(set(named), key=named.count) if named else None
        if not named:
            judge = "no judge run names a PR with a quote that passes the code checks"
        elif named.count(top) >= 2:
            judge = f"the judge runs agree on #{top}, but no agreeing run has high confidence"
        else:
            judge = "the judge runs do not agree on one PR"
        if none is None:
            agent = "the agent stage was skipped by the cost cap" if "agent" in skipped else "the agent was not run"
        elif none.get("origin"):
            agent = (f"the agent names #{none['origin']} at confidence {none.get('confidence')}; not accepted "
                     "(needs high, or medium with a validated trigger)")
        else:
            agent = "the agent found no supported cause"
        ev["reason"] = f"{judge}; {agent}"
    return {"origin_pr": o, "stage": STAGE.get(stage) if o else None, "stage_detail": stage if o else None,
            "confidence": conf, "evidence": ev}


@lru_cache(maxsize=None)
def _stored(name):
    return C.final(name, "full"), C.judge_answers(name), set(C._load(f"results-p3-{name}-judge-none-run1.jsonl")), \
        set(C._load(f"results-p3-{name}-hunt-run1.jsonl"))


def stored_answer(fix, needs_hunt=None):
    """A complete stored answer: the judge answered (and the hunt ran if it was due), or the agent ran on the abstention."""
    needs_hunt = needs_hunt or C.needs_hunt
    for name in STORED_SETS:
        final, ja, none, hunt = _stored(name)
        if fix not in final:
            continue
        a = ja[fix]
        if a["origin"] and (fix in hunt or not needs_hunt(fix, a)) or (not a["origin"] and fix in none):
            return name, explain(name, fix)
    return None, None


# ----------------------------------------------------------------------------- fresh run (frozen functions, own files)
class Runner:
    def __init__(self, judge=None, agent=None, needs_hunt=None):
        self.judge = judge or J.judge
        self.agent = agent or A.run
        self.needs_hunt = needs_hunt or C.needs_hunt

    def run(self, job, save):
        fix, name = job["fix_pr"], f"n8nflow-{job['id']}"
        job["result_set"] = name
        os.makedirs("/tmp/llm-worker-empty", exist_ok=True)

        def write(fn, row):
            with open(C.HERE + fn, "a") as fh:
                fh.write(json.dumps(row) + "\n")

        def stage(label, fn, call):
            if job["cost_usd"] + RESERVE[label] > CAP_USD:
                job["log"].append(f"{label}: skipped by cost cap (${CAP_USD:.2f})")
                job.setdefault("skipped", []).append(label)
                return None
            job["log"].append(f"{label}: started"); save()
            try:
                row = call()
            except Exception as e:
                row = {"fix": fix, "origin": None, "note": f"error {e}", "usd": 0}
            write(fn, row)
            job["cost_usd"] = round(job["cost_usd"] + (row.get("usd") or 0), 4)
            job["log"].append(f"{label}: origin {row.get('origin')}, ${row.get('usd') or 0:.3f}"); save()
            if str(row.get("note", "")).startswith("error") or (row.get("note") in ("unparsed", "no final answer") and not row.get("usd")):
                raise RuntimeError(f"{label}: {row.get('note')} (model call failed; no answer)")
            return row

        rows = {}
        for k in (1, 2):
            rows[k] = stage("judge", f"results-v3-{name}-run{k}.jsonl", lambda k=k: self.judge(fix, (), k))
        if rows[1] and rows[2] and not J.settled(rows[1], rows[2]):
            stage("judge", f"results-v3-{name}-run3.jsonl", lambda: self.judge(fix, (), 3))
        ja = C.judge_answers(name).get(fix)
        if ja and not ja["origin"]:
            stage("agent", f"results-p3-{name}-judge-none-run1.jsonl", lambda: self.agent(fix, (), 1))
        elif ja and self.needs_hunt(fix, ja):
            stage("hunt", f"results-p3-{name}-hunt-run1.jsonl", lambda: self.agent(fix, (), 1, hunt_pick=ja["origin"]))
        return explain(name, fix, tuple(job.get("skipped") or ()))


# ----------------------------------------------------------------------------- jobs + HTTP
class Service:
    def __init__(self, runner=None, gate=quota_gate, stored=stored_answer, commit=fix_commit, jobs_dir=JOBS):
        self.runner, self.gate, self.stored, self.commit, self.jobs_dir = runner or Runner(), gate, stored, commit, jobs_dir
        self.jobs, self.lock, self.busy = {}, threading.Lock(), None
        os.makedirs(jobs_dir, exist_ok=True)

    def save(self, job):
        with open(self.jobs_dir + job["id"] + ".json", "w") as fh:
            json.dump(job, fh, indent=1)

    def get(self, jid):
        if jid in self.jobs:
            return self.jobs[jid]
        p = self.jobs_dir + jid + ".json"
        return json.load(open(p)) if re.fullmatch(r"[0-9a-z-]+", jid) and os.path.exists(p) else None

    def start(self, fix, mode="auto", operator_w=None):
        jid = time.strftime("%Y%m%d%H%M%S") + f"-{fix}-{os.urandom(2).hex()}"
        job = {"id": jid, "fix_pr": fix, "mode": mode, "status": "queued", "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "kind": "replay" if mode == "replay" else "fresh",
               "stored_set": None, "stored_date": None, "cost_usd": 0.0, "cap_usd": CAP_USD, "source": None, "answer": None, "quota": None, "log": [], "error": None}
        self.jobs[jid] = job
        try:  # in every mode: is this fix already a known case (stored v3 answer in a set)?
            job["known_in"] = [n for n in STORED_SETS if fix in _stored(n)[0]]
        except Exception:
            job["known_in"] = None

        def end(status, **kw):
            job.update(status=status, finished=time.strftime("%Y-%m-%dT%H:%M:%S%z"), **kw)
            self.save(job)
            return job

        if mode in ("auto", "replay"):
            name, ans = self.stored(fix)
            if ans:
                p = C.HERE + f"results-v3-{name}-run1.jsonl"
                date = time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(p))) if os.path.exists(p) else None
                return end("done", kind="replay", stored_set=name, stored_date=date, answer=ans,
                           source=f"stored frozen v3 result (set {name}, run finished {date}); no model call")
            if mode == "replay":
                return end("refused", error="no stored v3 answer for this fix; use mode run")
        sha, _ = self.commit(fix)
        if not sha:
            return end("refused", error="fix PR is not a merge commit in the local n8n history clone (bench-work/n8n-history)")
        ok, info = self.gate(operator_w)
        job["quota"] = info
        if not ok:
            return end("refused", error="quota gate: " + info["reason"])
        with self.lock:
            if self.busy:
                return end("refused", error=f"busy: job {self.busy} runs; one fix at a time")
            self.busy = jid
        job.update(status="running", source="fresh frozen v3 run (judge_v3, agent_p3, cascade_v3 unchanged)")
        self.save(job)

        def work():
            try:
                ans = self.runner.run(job, lambda: self.save(job))
                end("done", answer=ans)
            except Exception as e:
                end("error", error=str(e)[:500], trace=traceback.format_exc()[-1500:])
            finally:
                with self.lock:
                    self.busy = None
        threading.Thread(target=work, daemon=True).start()
        return job


def handler(svc):
    class H(BaseHTTPRequestHandler):
        def reply(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                return self.reply(200, {"ok": True, "busy": svc.busy, "quota": quota_reading()})
            m = re.fullmatch(r"/attribute/([0-9a-z-]+)", self.path)
            job = svc.get(m.group(1)) if m else None
            return self.reply(200, job) if job else self.reply(404, {"error": "unknown job"})

        def do_POST(self):
            if self.path != "/attribute":
                return self.reply(404, {"error": "unknown path"})
            try:
                b = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
                fix = str(int(b["fix_pr"]))
                assert 0 < int(fix) < 10 ** 6
                mode = b.get("mode") or "auto"
                assert mode in ("auto", "replay", "run")
                ow = b.get("operator_W")
                ow = None if ow in (None, "") else float(ow)
            except Exception:
                return self.reply(400, {"error": 'body must be {"fix_pr": <number>, "mode": "auto|replay|run", "operator_W": <0..1>}'})
            job = svc.start(fix, mode, ow)
            return self.reply(202, {"id": job["id"], "status": job["status"]})

        def log_message(self, fmt, *args):
            sys.stderr.write(time.strftime("%H:%M:%S ") + (fmt % args) + "\n")
    return H


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")  # in compose: 0.0.0.0 inside the container, no published port
    ap.add_argument("--port", type=int, default=8093)
    a = ap.parse_args()
    print(f"attr-service on http://{a.host}:{a.port} (cap ${CAP_USD:.2f}/fix, one at a time)", flush=True)
    use_results_dir()
    ThreadingHTTPServer((a.host, a.port), handler(Service())).serve_forever()
