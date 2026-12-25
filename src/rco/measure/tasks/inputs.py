from __future__ import annotations

import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from rco.core import canon, gitread, textio
from rco.core.output import Exit, UsageError, timed
from rco.measure import baseline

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
