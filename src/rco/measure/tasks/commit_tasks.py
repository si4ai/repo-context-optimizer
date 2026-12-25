from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from rco.ci.affected import is_code, is_test
from rco.measure import tasks as _tasks

from .inputs import DEF_KINDS, _DEF_WORD, _SKIP_NAMES, _git, _rco, _cj, _blob, _tags, _row, _slice, _grep_block_end
from .subjects import Subject

def _t1(repo: Path, s: Subject, count) -> dict:
    task = {"id": "T1", "name": "find a definition and open it to change its signature"}
    _, tags = _tasks._tags(repo, s.sha, s.code)
    names: dict[str, int] = {}
    for t in tags:
        names[t.name] = names.get(t.name, 0) + 1
    cand = next((t for t in tags if t.kind in DEF_KINDS and names[t.name] == 1 and len(t.name) >= 5
                 and not t.name.startswith("_") and t.name.lower() not in _SKIP_NAMES), None)
    if cand is None:
        return {**task, "skipped": "no uniquely named definition in the changed files"}
    truth = {"path": cand.path, "line": cand.line}
    task["subject"] = {"symbol": cand.name, "sha": s.sha[:12]}
    task["truth"] = {"source": "ctags -x on the file at the commit", "answer": truth}
    src = _blob(repo, s.sha, cand.path) or ""
    rows = []
    # rco: map --get NAME, then read the line range of the non-test row
    _, out = _rco(repo, "map", s.sha, "--get", cand.name)
    try:
        found = json.loads(out)
    except ValueError:
        found = []
    rows_nt = [n for n in found if not is_test(n.get("path", ""))] or found
    pick = rows_nt[0] if rows_nt else None
    used = _cj([{k: n.get(k) for k in ("path", "lines", "sig")}
                for n in found]) if found else ""
    begin, end = (pick["lines"] if pick else (0, 0))  # the map's `lines` pair
    ok = bool(pick and pick["path"] == cand.path and begin <= cand.line <= end)
    follow = (_slice(_blob(repo, s.sha, pick["path"]) or "", begin, end) if pick else "")
    rows.append(_row("rco", 2, out, used, count, follow=follow, correct=ok))
    # grep: git grep -n -w -F NAME, pick the first non-test hit that looks like a definition
    rc, gout = _git(repo, "grep", "-n", "-w", "-F", cand.name, s.sha, "--")
    glines = [ln[len(s.sha) + 1:] for ln in gout.splitlines()]
    gtext = "\n".join(glines) + ("\n" if glines else "")
    hit = next((ln for ln in glines if not is_test(ln.split(":", 1)[0])
                and _DEF_WORD.search(ln.split(":", 2)[2] if ln.count(":") >= 2 else "")), None)
    gok, gfollow, gused = False, "", ""
    if hit:
        hp, hl, _ = hit.split(":", 2)
        gok = hp == cand.path and int(hl) == cand.line
        body = (_blob(repo, s.sha, hp) or "").splitlines()
        gfollow = _slice("\n".join(body), int(hl), _grep_block_end(body, int(hl)))
        gused = hit
    rows.append(_row("grep", 2, gtext, gused, count, follow=gfollow, correct=gok))
    task["rows"] = rows
    return task


def _t2(repo: Path, s: Subject, count) -> dict:
    task = {"id": "T2", "name": "which tests to run for the commit"}
    if not s.tests:
        return {**task, "skipped": "no commit among the newest 60 code commits changes a test file"}
    truth = sorted(s.tests)
    task["subject"] = {"base": s.parent[:12], "head": s.sha[:12]}
    task["truth"] = {"source": "test files the commit itself changed (must be selected)",
                     "answer": truth}
    _, out = _rco(repo, "tests", s.parent, s.sha)
    try:
        obj = json.loads(out)
    except ValueError:
        obj = {}
    listed = obj.get("tests") or []
    run_all = bool(obj.get("run_all"))
    ok = run_all or set(truth) <= set(listed)
    used = _cj({"run_all": run_all, "tests": listed})
    rows = [_row("rco", 1, out, used, count, correct=ok,
                 detail={"run_all": run_all, "listed": len(listed), "truth": len(truth)})]
    ctags_out, tags = _tasks._tags(repo, s.sha, s.code)
    pat = "\n".join(sorted({t.name for t in tags})) + "\n"
    with tempfile.NamedTemporaryFile("w", suffix=".pat", delete=False) as fh:
        fh.write(pat)
    try:
        rc, gout = _git(repo, "grep", "-l", "-w", "-F", "-f", fh.name, s.sha, "--")
    finally:
        Path(fh.name).unlink(missing_ok=True)
    files = [ln[len(s.sha) + 1:] for ln in gout.splitlines()]
    kept = [f for f in files if is_test(f)]
    gok = set(truth) <= set(kept)
    rows.append(_row("grep", 2, ctags_out + "\n".join(files) + "\n", "\n".join(kept), count,
                     correct=gok, detail={"listed": len(kept), "truth": len(truth)}))
    task["rows"] = rows
    return task


def _defs(repo: Path, rev: str, paths: list[str]) -> dict[tuple[str, str], str]:
    """Public definitions: no leading underscore, and no function nested in another one."""
    _, tags = _tasks._tags(repo, rev, paths)
    return {(t.path, t.name): t.text.strip() for t in tags
            if t.kind in DEF_KINDS | {"member"} and not t.name.startswith("_")
            and not (t.kind == "function" and t.indent > 0)}


def _t4(repo: Path, cands: list[Subject], count) -> dict:
    task = {"id": "T4", "name": "contract changes of the commit"}
    for s in cands[:12]:
        before, after = _defs(repo, s.parent, s.code), _defs(repo, s.sha, s.code)
        truth = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        if truth:
            break
    else:
        return {**task, "skipped": "none of the newest 12 code commits changes a definition's "
                                   "first line (ctags view)"}
    task["subject"] = {"base": s.parent[:12], "head": s.sha[:12]}
    task["truth"] = {"source": "ctags -x public definitions (no leading underscore, no nested "
                               "function) added, removed or with a changed first line, in "
                               "non-test code files",
                     "answer": [f"{p}:{n}" for p, n in truth]}
    _, out = _rco(repo, "diff", s.parent, s.sha)
    try:
        changes = json.loads(out).get("changes", [])
    except ValueError:
        changes = []
    src = [c for c in changes if not is_test(c.get("path", ""))]
    seen = {(c["path"], c["key"].rsplit(":", 1)[-1].split(".")[-1]) for c in src}
    hit = [t for t in truth if t in seen]
    used = _cj([{"key": c["key"], "op": c["op"]} for c in src])
    rows = [_row("rco", 1, out, used, count, correct=len(hit) == len(truth),
                 detail={"recall": f"{len(hit)}/{len(truth)}"})]
    rc, full = _git(repo, "diff", "-U0", s.parent, s.sha, "--", *s.code)
    part = "\n".join(ln for ln in full.splitlines()
                     if ln[:1] in "+-" and not ln.startswith(("+++", "---"))
                     and _DEF_WORD.search(ln)) + "\n"
    miss = [t for t in truth if not re.search(rf"\b{re.escape(t[1])}\b", part)]
    if not miss:
        rows.append(_row("grep (definition-line scan)", 1, part, part, count, correct=True,
                         detail={"recall": f"{len(truth)}/{len(truth)}"}))
    else:
        rows.append(_row("grep (definition-line scan, partial)", 1, part, part, count,
                         correct=False, detail={"recall": f"{len(truth) - len(miss)}/{len(truth)}"}))
        rows.append(_row("grep (completed by a full -U0 diff read)", 2, part, full, count,
                         rescans=1, rescan_text=full, correct=True,
                         detail={"recall": f"{len(truth)}/{len(truth)}"}))
    task["rows"] = rows
    return task
