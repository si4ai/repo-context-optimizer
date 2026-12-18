"""`rco baseline --tasks`: tokens to finish five fixed tasks, rco against grep or git (card 1418).

A MODELED agent, not a live agent run. For each task both sides get the same job
and one truth answer taken from git or ctags, not from rco. Per side the report
carries the steps, the re-scans, the tokens printed, the tokens used, the follow-up
file slice, the task cost, the density (used / cost) and whether the answer is
correct. rco is charged only for the JSON fields the task reads (modeled: which
fields a task reads is a judgement fixed in this file); grep and git are charged
for their full stdout, because a shell agent reads it top to bottom. Tokens come
from one tokenizer for both sides, named in the output.

Tasks run on the newest code commit that also changes a test file (else the newest
code commit): T1 find a definition and open it, T2 which tests to run, T4 contract
changes of the commit; and on the newest two diverged branch tips of merge commits:
T3 can one merge onto the other, T5 merge order of the pair. A task whose input the
history lacks is reported as skipped with the reason, never as a pass.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from rco import __version__
from rco.ci.affected import is_code, is_test
from rco.core import canon, gitread, textio
from rco.core.diff import changed_paths
from rco.core.output import Exit, UsageError, timed
from rco.measure import baseline
from rco.measure.metrics import _regular

SCHEMA = "rco.baseline.tasks/1"
MODELED = ("modeled, not a live agent run: rco is charged only for the JSON fields the task "
           "reads, and which fields a task reads is a judgement fixed in the code")
DEF_KINDS = frozenset({"function", "class", "method", "struct", "interface", "enum", "trait",
                       "procedure", "subroutine", "type", "module"})
_DEF_WORD = re.compile(
    r"\b(def|class|function|func|fn|struct|enum|interface|trait|type|sub|proc|impl|module|"
    r"procedure|subroutine|object|record|message|service)\b")
_SKIP_NAMES = frozenset({"main", "setup", "teardown", "run", "test", "init", "build"})


def assumptions(tokenizer: str, is_estimate: bool) -> list[str]:
    tok = ("tokens are chars/4 (estimate); install tiktoken for real counts" if is_estimate
           else f"tokens are counted with {tokenizer}, the same for both sides")
    return [
        MODELED,
        "grep and git are charged their full stdout plus re-scans and follow-up file slices",
        "truth answers come from git (merge-tree, ls-tree, show) or ctags, never from rco; "
        "a git merge-tree side is its own truth for T3 and T5",
        "no edit, test run or retry loop of a real agent is included",
        "a task whose input the history lacks is skipped, with the reason",
        tok,
    ]


def _run(cmd: list[str], cwd: Path | None = None, stdin: str | None = None,
         env: dict[str, str] | None = None) -> tuple[int, str]:
    p = textio.run_outside(cmd, cwd=cwd, input=None if stdin is None else textio.encode_outside(stdin),
                           env=env)
    return p.returncode, textio.decode_outside(p.stdout)


def _git(repo: Path, *args: str) -> tuple[int, str]:
    return _run(["git", "-C", str(repo), *args])


def _rco(repo: Path, *args: str) -> tuple[int, str]:
    """Run this very rco as a child, so stdout is what a shell agent would read. The child
    imports rco from where this process did, even when that is a path pytest added."""
    src = str(Path(__file__).resolve().parents[2])
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [src, os.environ.get("PYTHONPATH")]))}
    return _run([sys.executable, "-m", "rco", *args, "--repo", str(repo), "--format", "json"], env=env)


def _cj(obj) -> str:
    return textio.decode_outside(canon.canonical_json(obj))


def _blob(repo: Path, rev: str, path: str) -> str | None:
    """The text of path at rev, None when rev has no such file. Read through gitread, so
    the run reads each blob once however often a task asks (card 1574)."""
    try:
        ents = {e.path: e for e in gitread.ls_tree(repo, gitread.resolve(repo, rev))}
    except UsageError:
        return None
    e = ents.get(path)
    if e is None or e.mode == gitread.MODE_SUBMODULE:
        return None
    # task text is slices of the file as it is (line ranges, ctags input), not a derived
    # view, and raw text is never stored: read it through Sources, the reader's lazy bytes
    # (card 1594 step 5; the git grep and diff calls stay with the adapter)
    from rco.core.sources import Sources
    return textio.decode_outside(Sources(repo, [e])[path])


@dataclass(frozen=True)
class Tag:
    name: str
    kind: str
    line: int
    path: str
    text: str
    indent: int = 0


def _tags(repo: Path, rev: str, paths: list[str]) -> tuple[str, list[Tag]]:
    """`ctags -x` over the files as they are at rev: its stdout and the parsed tags."""
    ctags = baseline._ctags_bin()
    with tempfile.TemporaryDirectory(prefix="rco-tasks-") as tmp:
        root = Path(tmp)
        have: list[str] = []
        for p in paths:
            text = _blob(repo, rev, p)
            if text is None:
                continue
            dest = root / p
            dest.parent.mkdir(parents=True, exist_ok=True)
            textio.Output.write_file(dest, text)
            have.append(p)
        if not have:
            return "", []
        rc, out = _run([ctags, "-x", *have], cwd=root)
        if rc != 0 and not out:
            raise UsageError("ctags -x failed")
    lines_of = {p: (_blob(repo, rev, p) or "").splitlines() for p in have}
    tags = []
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4 and parts[2].isdigit():
            n, src = int(parts[2]), lines_of.get(parts[3], [])
            ind = len(src[n - 1]) - len(src[n - 1].lstrip()) if 0 < n <= len(src) else 0
            tags.append(Tag(parts[0], parts[1], n, parts[3],
                            parts[4] if len(parts) > 4 else "", ind))
    return out, tags


def _row(side: str, steps: int, printed: str, used: str, count: Callable[[str], int], *,
         follow: str = "", rescans: int = 0, rescan_text: str = "", correct: bool,
         detail: dict | None = None) -> dict:
    p, u, f, r = count(printed), count(used), count(follow), count(rescan_text)
    cost = (u if side == "rco" else p + r) + f
    row = {"side": side, "steps": steps, "rescans": rescans, "printed": p + r, "used": u,
           "follow_up": f, "task_cost": cost,
           "density": round(u / cost, 2) if cost else 0, "correct": correct}
    if detail:
        row["detail"] = detail
    return row


def _slice(text: str, first: int, last: int) -> str:
    return "\n".join(text.splitlines()[first - 1:last])


def _grep_block_end(lines: list[str], at: int) -> int:
    """1-based last line a shell agent reads for the definition at line `at`: down to the
    line before the next non-blank line indented no deeper, ignoring closers."""
    def indent(s: str) -> int:
        return len(s) - len(s.lstrip())
    base = indent(lines[at - 1])
    end = at
    for i in range(at, len(lines)):
        s = lines[i]
        if not s.strip():
            continue
        if indent(s) <= base and not s.strip().startswith(("}", ")", "]", "end")):
            break
        end = i + 1
    return end


# -- the commit and the branch pair the tasks run on ------------------------------------

@dataclass(frozen=True)
class Subject:
    sha: str
    parent: str
    code: list[str]
    tests: list[str]


def _candidates(repo: Path, max_files: int) -> list[Subject]:
    """The newest 60 code commits with a parent, each with its changed code and test files."""
    found = []
    for sha, parent in baseline._code_commits(repo, 60):
        if parent is None:
            continue
        head_e, base_e = gitread.ls_tree(repo, sha), gitread.ls_tree(repo, parent)
        tree = _regular(head_e)
        ch = [p for p in changed_paths(base_e, head_e) if p in tree]
        code = [p for p in ch if is_code(p) and not is_test(p)]
        tests = [p for p in ch if is_test(p)]
        if code and len(code) + len(tests) <= max_files:
            found.append(Subject(sha, parent, code, tests))
    return found


def _pick_commit(cands: list[Subject]) -> Subject | None:
    """Newest commit that also changes a test file, else the newest."""
    return next((c for c in cands if c.tests), cands[0] if cands else None)


def _pick_pair(repo: Path) -> tuple[str, str, str] | None:
    """(branch tip, other tip, their merge-base): second parents of recent merge commits,
    the newest pair where neither contains the other."""
    rc, out = _git(repo, "log", "--merges", "-n", "40", "--format=%H %P")
    tips: list[str] = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] not in tips:
            tips.append(parts[2])
    for i, a in enumerate(tips):
        for b in tips[i + 1:]:
            rc, mb = _git(repo, "merge-base", a, b)
            mb = mb.strip()
            if rc == 0 and mb and mb not in (a, b):
                return a, b, mb
    return None


# -- the tasks -------------------------------------------------------------------------

def _t1(repo: Path, s: Subject, count) -> dict:
    task = {"id": "T1", "name": "find a definition and open it to change its signature"}
    _, tags = _tags(repo, s.sha, s.code)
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
    ctags_out, tags = _tags(repo, s.sha, s.code)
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
    _, tags = _tags(repo, rev, paths)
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


@dataclass(frozen=True)
class TasksReport:
    obj: dict

    def to_obj(self) -> dict:
        return self.obj

    def exit_code(self) -> Exit:
        return Exit.OK

    def to_markdown(self) -> str:
        o = self.obj
        out = [f"# rco baseline --tasks  (HEAD={o['head'][:7]}, {o['tokenizer']})", "",
               f"**{MODELED}.**", "",
               "| task | side | steps | re-scans | printed | used | follow-up | task cost | "
               "density | correct |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---|"]
        for t in o["tasks"]:
            if "skipped" in t:
                out.append(f"| {t['id']} {t['name']} | skipped: {t['skipped']} | | | | | | | | |")
                continue
            for r in t["rows"]:
                out.append(f"| {t['id']} {t['name']} | {r['side']} | {r['steps']} | {r['rescans']} "
                           f"| {r['printed']} | {r['used']} | {r['follow_up']} | **{r['task_cost']}** "
                           f"| {r['density']} | {'yes' if r['correct'] else '**no**'} |")
        return "\n".join(out) + "\n"


def tasks(repo: Path, max_files: int, count: Callable[[str], int],
          tokenizer: str = "estimate chars/4") -> TasksReport:
    if max_files < 1:
        raise UsageError("--max-files must be at least 1")
    if not gitread.has_commit(repo):
        raise UsageError("no commits to measure")
    baseline._ctags_bin()  # the grep side needs it; fail before any task runs
    cands = _candidates(repo, max_files)
    subj = _pick_commit(cands)
    if subj is None:
        raise UsageError("no code commit with a parent to run the tasks on")
    pair = _pick_pair(repo)
    is_est = tokenizer.startswith("estimate")
    with timed("baseline --tasks"):
        done = [_t1(repo, subj, count), _t2(repo, subj, count), _t3(repo, pair, count),
                _t4(repo, cands, count), _t5(repo, pair, count)]
    done.sort(key=lambda t: t["id"])
    return TasksReport({
        "schema": SCHEMA,
        "rco_version": __version__,
        "head": gitread.resolve(repo, "HEAD"),
        "commit": subj.sha,
        "parent": subj.parent,
        "modeled": True,
        "tokenizer": "chars/4 (estimate)" if is_est else tokenizer,
        "tokenizer_is_estimate": is_est,
        "assumptions": assumptions(tokenizer, is_est),
        "tasks": done,
    })


def from_args(repo: Path, args, count: Callable[[str], int], tokenizer: str) -> TasksReport:
    """The `rco baseline --tasks` command: it takes only --max-files."""
    if args.grep or args.pr is not None or args.last is not None or args.since:
        raise UsageError("--tasks takes only --max-files, not --grep, --pr, --last or --since")
    return tasks(repo, args.max_files, count, tokenizer)
