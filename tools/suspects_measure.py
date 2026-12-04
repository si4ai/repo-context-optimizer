#!/usr/bin/env python3
"""Precision and recall of `rco suspects` on the seeded fixtures (card 1466).

  python3 tools/suspects_measure.py [--set dev|held|diff|all] [--min-confidence medium]
                                    [--format markdown|json]

Every Case in tools/suspects_corpus.py goes into one git repository (one folder
each) and one tree scan; every DiffCase is its own two-commit repository and one
--diff scan. A finding counts as a true positive when its (path, line, sign) is
one the case expects, as a false positive when it is not, and an expectation
with no finding is a miss. Precision is TP / (TP + FP) and recall is
TP / (TP + miss), per sign and overall. Counts are exact; nothing is rounded
before the division. A sign with no expectation in a set has no recall, and one
with no finding has no precision: both print as "-".
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from rco.ci import suspect_rules as R  # noqa: E402
from rco.ci import suspects  # noqa: E402
from tools import suspects_corpus as K  # noqa: E402

_ENV = {"GIT_AUTHOR_NAME": "m", "GIT_AUTHOR_EMAIL": "m@example.com", "GIT_COMMITTER_NAME": "m",
        "GIT_COMMITTER_EMAIL": "m@example.com", "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_TERMINAL_PROMPT": "0"}


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, **_ENV}
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=env, text=True).stdout


def _write(repo: Path, rel: str, text: str) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _commit(repo: Path, msg: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "--allow-empty", "-qm", msg)
    return _git(repo, "rev-parse", "HEAD").strip()


def _line_of(text: str, needle: str) -> int:
    """The 1-based line holding needle; "" is line 1."""
    if not needle:
        return 1
    for i, ln in enumerate(text.split("\n"), 1):
        if needle in ln:
            return i
    raise ValueError(f"seed text {needle!r} is not in the file")


def _tree_run(cases: tuple[K.Case, ...], min_conf: str) -> tuple[set, set]:
    """(expected, found) as sets of (path, line, sign) for one tree scan of every case."""
    with tempfile.TemporaryDirectory(prefix="suspects-measure-") as tmp:
        repo = Path(tmp)
        _git(repo, "init", "-q", "-b", "main")
        want: set[tuple[str, int, int]] = set()
        for c in cases:
            rel = f"{c.name}/{c.path}"
            _write(repo, rel, c.text)
            want |= {(rel, _line_of(c.text, needle), sign) for sign, needle in c.expect}
        _commit(repo, "corpus")
        rep = suspects.suspects(repo, [], False, None, [], [], min_conf, False)
    return want, {(f.path, f.line, f.sign) for f in rep.findings}


def _expected_line(c: K.DiffCase, path: str, needle: str) -> int:
    """A needle starting "base:" is looked up in the base file (a removed line), else at head."""
    if needle.startswith("base:"):
        return _line_of(c.base[path], needle[5:])
    return _line_of(c.head.get(path, c.base.get(path, "")), needle)


def _diff_run(cases: tuple[K.DiffCase, ...], min_conf: str) -> tuple[set, set]:
    want: set[tuple[str, int, int]] = set()
    found: set[tuple[str, int, int]] = set()
    for c in cases:
        with tempfile.TemporaryDirectory(prefix="suspects-diff-") as tmp:
            repo = Path(tmp)
            _git(repo, "init", "-q", "-b", "main")
            for p, t in c.base.items():
                _write(repo, p, t)
            base = _commit(repo, "base")
            for p in {*c.base, *c.head}:
                if p not in c.head:
                    (repo / p).unlink()
            for p, t in c.head.items():
                _write(repo, p, t)
            head = _commit(repo, "head")
            rep = suspects.suspects(repo, [base, head], True, None, [], list(c.scope), min_conf, False)
        want |= {(f"{c.name}/{p}", _expected_line(c, p, needle), sign) for sign, p, needle in c.expect}
        found |= {(f"{c.name}/{f.path}", f.line, f.sign) for f in rep.findings}
    return want, found


def measure(which: str, min_conf: str = "medium") -> dict:
    """{"signs": {sign: {tp, fp, miss}}, "total": {...}} for the chosen set."""
    sets = {"dev": lambda: _tree_run(K.DEV, min_conf), "held": lambda: _tree_run(K.HELD, min_conf),
            "diff": lambda: _diff_run(K.DIFF, min_conf)}
    names = list(sets) if which == "all" else [which]
    count: dict[int, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "miss": 0})
    detail: dict[str, list] = {"miss": [], "fp": []}
    for name in names:
        want, found = sets[name]()
        for _, _, sign in want & found:
            count[sign]["tp"] += 1
        for item in sorted(found - want):
            count[item[2]]["fp"] += 1
            detail["fp"].append([name, *item])
        for item in sorted(want - found):
            count[item[2]]["miss"] += 1
            detail["miss"].append([name, *item])
    signs = {s: dict(count[s]) for s in sorted(count)}
    total = {k: sum(v[k] for v in signs.values()) for k in ("tp", "fp", "miss")}
    return {"set": which, "min_confidence": min_conf, "signs": signs, "total": total, "detail": detail}


def _ratio(num: int, den: int) -> str:
    return f"{num / den:.2f}" if den else "-"


def table(result: dict) -> str:
    """The result as a markdown table: one row per sign and one for all."""
    out = ["| sign | seeded | found | false positives | precision | recall |", "|---|---|---|---|---|---|"]
    rows = [(f"{s} {R.SIGNS[s]}", v) for s, v in result["signs"].items()] + [("all", result["total"])]
    for label, v in rows:
        seeded = v["tp"] + v["miss"]
        out.append(f"| {label} | {seeded} | {v['tp']} | {v['fp']} | {_ratio(v['tp'], v['tp'] + v['fp'])} "
                   f"| {_ratio(v['tp'], seeded)} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", choices=("dev", "held", "diff", "all"), default="all")
    ap.add_argument("--min-confidence", choices=("low", "medium", "high"), default="medium")
    ap.add_argument("--format", choices=("markdown", "json"), default="markdown")
    ap.add_argument("--misses", action="store_true", help="also list each miss and false positive on stderr")
    a = ap.parse_args(argv)
    res = measure(a.set, a.min_confidence)
    sys.stdout.write(json.dumps(res, indent=1) + "\n" if a.format == "json" else table(res))
    if a.misses:
        for kind in ("miss", "fp"):
            for row in res["detail"][kind]:
                print(f"{kind}: {row}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
