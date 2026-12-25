from __future__ import annotations

import json
from pathlib import Path

from .inputs import _git, _rco, _cj, _row

def _mt(repo: Path, onto: str, branch: str) -> tuple[int, str]:
    rc, out = _git(repo, "merge-tree", "--write-tree", onto, branch)
    return rc, out


def _t3(repo: Path, pair, count) -> dict:
    task = {"id": "T3", "name": "can a branch merge onto another"}
    if pair is None:
        return {**task, "skipped": "no two diverged merge-commit branch tips in the last 40 merges"}
    a, b, _ = pair
    rc, gout = _mt(repo, b, a)
    truth_clean = rc == 0
    task["subject"] = {"branch": a[:12], "onto": b[:12]}
    task["truth"] = {"source": "git merge-tree --write-tree (exit code)",
                     "answer": {"clean": truth_clean}}
    _, out = _rco(repo, "merge-check", a, "--onto", b)
    try:
        br = json.loads(out)["onto"]["branches"][0]
    except (ValueError, KeyError, IndexError):
        br = {}
    used = _cj({"clean": br.get("clean"), "conflicts": br.get("conflicts")})
    rows = [_row("rco", 1, out, used, count, correct=br.get("clean") is truth_clean)]
    printed = f"{gout}exit {rc}\n"
    rows.append(_row("git", 1, printed, f"exit {rc}\n" if truth_clean else printed, count,
                     correct=True, detail={"note": "this side is the truth"}))
    task["rows"] = rows
    return task


def _t5(repo: Path, pair, count) -> dict:
    task = {"id": "T5", "name": "merge order of two open branches"}
    if pair is None:
        return {**task, "skipped": "no two diverged merge-commit branch tips in the last 40 merges"}
    a, b, base = pair
    rc, pout = _mt(repo, b, a)
    truth_clean = rc == 0
    task["subject"] = {"branches": [a[:12], b[:12]], "onto": base[:12]}
    task["truth"] = {"source": "git merge-tree --write-tree of the pair (text conflicts)",
                     "answer": {"pair_conflicts": not truth_clean}}
    _, out = _rco(repo, "merge-check", "--order", a, b, "--onto", base)
    try:
        obj = json.loads(out)
    except ValueError:
        obj = {}
    pairs = obj.get("pairs") or []
    flat = {x for grp in obj.get("order", []) for x in grp}
    ok = bool(pairs) and (not pairs[0].get("conflicts")) == truth_clean and {a, b} <= flat
    used = _cj({"order": obj.get("order"),
                "pairs": [{"conflicts": p.get("conflicts")} for p in pairs]})
    rows = [_row("rco", 1, out, used, count, correct=ok)]
    texts = []
    for onto, br in ((base, a), (base, b), (a, b)):
        r, o = _mt(repo, onto, br)
        texts.append(f"{o}exit {r}\n")
    both = "".join(texts)
    rows.append(_row("git", 3, both, both, count, correct=True,
                     detail={"note": "three merge-tree calls; the pair call is the truth"}))
    task["rows"] = rows
    return task
