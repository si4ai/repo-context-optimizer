"""Mine a repo's history for stale-doc recall of `rco diff --stale-docs` (card 1488).

For each of the last K first-parent commits C (a merge is one pull request), the
diff C^1..C gives the removed and changed contracts and `stale_docs` gives the
doc spans at C that name them and that C left untouched.

Truth: a later commit D among the next N first-parent commits removes or
rewrites a doc line that exists unchanged at C (C did not add it) and names the
contract (see _names: a flag with its command's last word on the same line, a
command by its whole path, a code name in backticks that is not a prose word).
That line was stale at C. The truth does not use the linker's span, scope or
heading logic, but it does share its idea of naming, so it measures misses of
scoping and spans, not prose that describes a contract without naming it.

- recall: truth lines that fall inside a span stale_docs listed for that contract
  at C, over all truth lines;
- confirmed share: flagged spans that a later commit edited (a lower bound on
  precision: docs can stay stale for longer than N commits);
- flagged spans per commit with a removed or changed contract.

Output: one JSON object on stdout. Usage:
    python tools/doclinks_mine.py REPO [--commits K] [--window N]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from rco.core import diff as rdiff
from rco.core import doclinks, gitread


def _git(repo: Path, *a: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True,
                          check=True).stdout


def _tok(n: str) -> str:
    return r"(?<![\w-])" + re.escape(n) + r"(?![\w-])"


def _names(c: doclinks.Contract, line: str) -> bool:
    """The doc line names the contract: a flag with its command's last word on the line, a
    command by its whole path, a class/function/method in backticks when the name is not a
    prose word (snake_case, camelCase) or is written as a call. Routes by their path."""
    if c.kind == "flag":
        cmd = c.qn.rsplit(" ", 1)[0].split()[-1].rsplit("/", 1)[-1]
        return bool(re.search(_tok(c.name), line) and re.search(_tok(cmd), line))
    if c.kind == "command":
        return re.search(_tok(c.qn), line) is not None
    if c.kind == "route":
        return c.qn.split(" ", 1)[-1] in line
    code = " ".join(m.group(2) for m in doclinks._TICK.finditer(line))
    return bool(re.search(_tok(c.name) + r"\(", code) or (
        doclinks._distinct(c.name) and re.search(_tok(c.name), code)))


def _doc_edits(repo: Path, d: str) -> dict[str, list[str]]:
    """doc path -> texts of lines commit d removed (its first-parent diff)."""
    out: dict[str, list[str]] = {}
    for path, (_, removed) in gitread.diff_lines(repo, d + "^1", d).items():
        if doclinks.is_doc_path(path):
            out.setdefault(path, []).extend(t for _, t in removed)
    return out


def mine(repo: Path, k: int, n: int) -> dict:
    shas = _git(repo, "rev-list", "--first-parent", "-n", str(k + n), "HEAD").split()[::-1]
    edits = {s: _doc_edits(repo, s) for s in shas[1:]}
    truth = found = flagged = confirmed = commits = in_code = 0
    by_kind: dict[str, int] = {}
    rows = []
    for i in range(1, min(k, len(shas))):
        c, later = shas[i], shas[i + 1:i + 1 + n]
        rep = rdiff.diff(repo, c + "^1", c, progress="mine")
        want = [ch for ch in rep.changes if ch.op in ("removed", "changed")
                and ch.kind in doclinks._LINKED_KINDS]
        if not want:
            continue
        commits += 1
        stale, files = doclinks.stale_docs(repo, c + "^1", c, rep.changes)
        spans_of = {st.key: st.docs for st in stale}
        later_lines = [(p, t) for d in later for p, ts in edits.get(d, {}).items() for t in ts]
        own = gitread.diff_lines(repo, c + "^1", c)
        for st in stale:
            for s in st.docs:
                if not doclinks.is_doc_path(s.path):
                    in_code += 1  # a docstring span: later doc-file edits cannot confirm it
                    continue
                flagged += 1
                by_kind[st.kind] = by_kind.get(st.kind, 0) + 1
                body = set(doclinks.span_text(files, s).split("\n"))
                if any(p == s.path and t in body for p, t in later_lines):
                    confirmed += 1
        doc_text = {p: files[p].decode("utf-8", "replace").split("\n") for p in files
                    if doclinks.is_doc_path(p)}
        added_here = {p: {doc_text[p][j - 1] for j in own[p][0] if j <= len(doc_text[p])}
                      for p in doc_text if p in own}
        for ch in want:
            con = doclinks.contract_of_key(ch.key)
            for p, t in later_lines:
                if not _names(con, t) or p not in doc_text or t not in doc_text[p] \
                        or t in added_here.get(p, ()):
                    continue
                truth += 1
                lines = doc_text[p]
                hit = any(s.path == p and t in lines[s.start - 1:s.end] for s in spans_of.get(ch.key, ()))
                found += hit
                rows.append({"commit": c[:12], "key": ch.key, "doc": p, "line": t[:120], "hit": hit})
    return {"repo": str(repo), "head": shas[-1][:12] if shas else "", "commits": k, "window": n,
            "commits_with_contract_changes": commits, "truth_lines": truth, "found": found,
            "recall": round(found / truth, 3) if truth else None,
            "flagged_spans": flagged, "flagged_docstring_spans": in_code,
            "flagged_by_kind": dict(sorted(by_kind.items())), "confirmed_spans": confirmed,
            "confirmed_share": round(confirmed / flagged, 3) if flagged else None,
            "flagged_per_commit": round(flagged / commits, 2) if commits else None,
            "truth": rows}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("repo", type=Path)
    ap.add_argument("--commits", type=int, default=200)
    ap.add_argument("--window", type=int, default=10)
    a = ap.parse_args(argv)
    json.dump(mine(a.repo, a.commits, a.window), sys.stdout, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
