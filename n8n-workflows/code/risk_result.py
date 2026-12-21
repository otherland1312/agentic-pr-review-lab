# Risk result (no LLM, no imports). It shows facts and a hint for the reviewer. It does not say how many people must approve:
# an earlier version with a model tier failed our test on past PRs (AGENT-PR-RISK.md). So the model gives a hint only.
# Input: {pr, risk_rules, risk_answer: {parsed, usage, error}}. Output: {pr, risk, comment_md, file_name}.
item = _items[0]["json"]
pr = item.get("pr") or {}
rules = item.get("risk_rules") or {"floor": "medium", "reasons": [{"why": "the code rules did not run", "file": ""}]}
ans = item.get("risk_answer") or {}
model = ans.get("parsed") if isinstance(ans.get("parsed"), dict) else None


def text(x, n):
    s = " ".join(str(x if x is not None else "").split())[:n]
    for a, b in (("<", "&lt;"), (">", "&gt;"), ("|", "/"), ("`", "'"), ("@", "(at)"), ("](", "] (")):
        s = s.replace(a, b)
    return s


ok = bool(model) and isinstance(model.get("reason"), str) and bool(model["reason"].strip())
reasons = rules.get("reasons") or []
risk = {"person_by_rule": bool(reasons), "rule_reasons": reasons, "lines": rules.get("lines"), "files": rules.get("files"),
        "reason": text(model.get("reason"), 600) if ok else None,
        "file": text(model.get("file"), 200) if ok else None, "check": text(model.get("check"), 700) if ok else None,
        "error": None if ok else text(ans.get("error") or "no valid answer from the model", 300),
        "usd": (ans.get("usage") or {}).get("listUsd")}
head = "a code rule asks for a person" if reasons else "no code rule applies (this does not mean: safe)"
lines = [f"## Risk check: {head}", "",
         f"PR #{pr.get('number')}: {text(pr.get('title'), 200)}", "",
         "**For the reviewer.** This note does not decide who approves.", "",
         "### Facts (no model)", "",
         f"- Size: {risk['lines']} changed lines in {risk['files']} files"]
lines += [f"- {text(r.get('why'), 200)}: `{text(r.get('file'), 200)}`" for r in reasons]
lines += ["", "### What can go wrong (model opinion)", ""]
if ok:
    lines.append(f"- {risk['reason']}")
    if risk["file"]:
        lines.append(f"- Main file: `{risk['file']}`")
    if risk["check"]:
        lines.append(f"- Look at first: {risk['check']}")
else:
    lines.append(f"- No valid answer ({risk['error']}).")
return [{"json": {"pr": pr, "risk": risk, "comment_md": "\n".join(lines) + "\n",
                  "file_name": f"risk-pr-{pr.get('number')}.md"}}]
