"""readers by path behind `rco tests`: code files whose text, globs or repo walks name a changed file (split from ci/affected.py, card 1619)."""
from __future__ import annotations

import hashlib
import re
from typing import Iterable, Mapping, Sequence

from rco.ci.nodes import code_text, reads_repo, scanned, tree_scans, tree_scans_in
from rco.core.reader import BaseReader
from rco.core import textio

from rco.ci.affected.path_classes import _python


def _named(alt: bytes, rx: "re.Pattern[bytes]", text: bytes) -> list[bytes]:
    """rx.findall(text), once per run for the same names and text (branches of one plan
    scan the same files for the same changed names)."""
    from rco.core import memo
    return memo.cached("readers_named", (alt, text), lambda: rx.findall(text))


def readers_by_path(changed: Sequence[str], sources: Iterable[Mapping[str, bytes]],
                    paths: Iterable[str] = ()) -> dict[str, tuple[str, ...]]:
    """Changed path -> code files whose text names its file name (not the file itself).

    A Python file names it only in code: a comment or docstring is prose.

    paths: every path in the repo. When another file shares the changed file's
    name (`docs/README.md` beside `README.md`), a reader must also name its
    directory next to the name (`docs/README.md`, `"docs" / "README.md"`), so
    code that names the root README does not read the one under docs/ (card 1410).
    """
    from rco.core.sources import Sources, paths_key
    srcs = list(sources)
    if srcs and all(isinstance(x, Sources) for x in srcs):  # kept by blob ids (card 1582)
        paths = list(paths)
        got = srcs[0].reader.like(NameReader).cached("readers_by_path",
                              [paths_key(changed), [x.key() for x in srcs], paths_key(paths)],
                              lambda: {p: list(r) for p, r in _readers_by_tokens(changed, srcs, paths).items()},
                              code=("rco.ci.affected", "rco.ci.nodes"))
        return {p: tuple(r) for p, r in got.items()}
    return _readers_by_path(changed, srcs, paths)


_NAME_RUN = re.compile(rb"[\w.-]+")
_NAME_CHARS = re.compile(r"[\w.-]+", re.ASCII)


def _run_names(text: bytes) -> list[list[str]]:
    """Each distinct run of name characters as the names the readers regex can match at its
    start, longest first: the whole run, or a prefix the run continues with `.` then `.` or its
    end (`plan.py.` ends a sentence). The runs are ASCII, so they decode losslessly."""
    out: set[tuple[str, ...]] = set()
    for m in _NAME_RUN.finditer(text):
        r = m.group()
        names = [r] + [r[:k] for k in range(len(r) - 1, 0, -1)
                       if r[k:k + 1] == b"." and (k + 1 == len(r) or r[k + 1:k + 2] == b".")]
        out.add(tuple(textio.decode_outside(n) for n in names))
    return [list(t) for t in sorted(out)]


class NameReader(BaseReader):
    """The view of a file that readers_by_path needs: its name runs (_name_tokens).

    Also serves the composite rows keyed over the files it read (readers_by_path) and the
    directory check of a shared name (readers_in_dir), through cached()."""

    name = "name_tokens"
    code = ("rco.ci.affected", "rco.ci.nodes")

    def parts(self, sources, path):
        return [path, sources.blob(path)]

    def build(self, path, data):
        return _name_tokens(path, data)


def _name_tokens(path: str, text: bytes) -> dict:
    """What readers_by_path needs from one file, for any changed set (card 1592): the name runs
    of its text. The code runs of a Python file are a separate view (CodeNameReader), built
    only for a file whose raw runs name a changed file (card 1480)."""
    return {"raw": _run_names(text)}


class CodeNameReader(BaseReader):
    """The name runs of a Python file's code text: what readers_by_path scans in place of the
    raw runs when a comment or docstring could name a file (card 1410)."""

    name = "name_code_tokens"
    code = ("rco.ci.affected", "rco.ci.nodes")

    def parts(self, sources, path):
        return [path, sources.blob(path)]

    def build(self, path, data):
        text = code_text(data, written=not reads_repo(path, data)) or data
        return None if text == data else _run_names(text)


def _readers_by_tokens(changed: Sequence[str], sources, paths: Iterable[str] = ()) -> dict[str, tuple[str, ...]]:
    """_readers_by_path from each file's name runs kept by blob id: a file is read only when
    the store lacks its runs, or to check a directory next to a name two files share."""
    from typing import cast
    from rco.core.sources import Sources
    paths = list(paths)
    names: dict[str, list[str]] = {}
    for p in changed:
        name = p.rsplit("/", 1)[-1]
        if not name.startswith("__"):
            names.setdefault(name, []).append(p)
    if not names:
        return {}
    if not all(_NAME_CHARS.fullmatch(n) for n in names):  # a name the runs cannot hold
        return _readers_by_path(changed, sources, paths)
    count: dict[str, int] = {}
    for q in paths:
        n = q.rsplit("/", 1)[-1]
        if n in names:
            count[n] = count.get(n, 0) + 1
    shared = {p for ps in names.values() for p in ps if "/" in p and count.get(p.rsplit("/", 1)[-1], 0) > 1}
    want = {n: n for n in names}
    seen: set[tuple[str, str]] = set()
    code = ("rco.ci.affected", "rco.ci.nodes")
    # (source, changed path, reader path, needs the directory check), in the order found
    hits: list[tuple[int, str, str, bool]] = []
    checks: dict[int, list[tuple[int, str, str]]] = {}  # source -> its (source, reader, changed) checks
    for si, src in enumerate(sources):
        todo = [p for p in src if (p, src.blob(p)) not in seen]
        seen.update((p, src.blob(p)) for p in todo)
        toks = cast("dict[str, dict]", src.reader.like(NameReader).get(src, todo))
        # only a file whose raw runs name a changed file can be its reader: build the code
        # runs of those Python files alone, in one batch, not of every Python file (card 1480)
        cand = [path for path in todo
                if any(c in want for run in toks[path]["raw"] for c in run)]
        py = [path for path in cand if _python(path)]
        # a later run with another changed set can make any Python file whose raw runs name a
        # repo file name its reader: while this run holds its bytes (a cold read of its name
        # runs), keep its code runs too, in the same batch, so that later run reads no
        # unchanged blob (card 1480)
        if isinstance(src, Sources):
            base = {q.rsplit("/", 1)[-1] for q in paths} | set(names)
            py += [path for path in todo if _python(path) and path not in py and path in src._data
                   and any(n in base for run in toks[path]["raw"] for n in run)]
        code_runs = cast("dict[str, list | None]", src.reader.like(CodeNameReader).get(src, py)) if py else {}
        for path in cand:
            raw = toks[path]["raw"]
            runs = code_runs[path] if code_runs.get(path) is not None else raw
            hit = {next(c for c in run if c in want) for run in runs if any(c in want for c in run)}
            for m in hit:
                for p in names[want[m]]:
                    if p == path:
                        continue
                    hits.append((si, p, path, p in shared))
                    if p in shared:
                        checks.setdefault(si, []).append((si, path, p))
    # every directory check in one batch per source, not one cached() per pair (card 1601);
    # same view, key parts and code
    ok: dict[tuple[int, str, str], object] = {}
    for si, ks in checks.items():
        src = sources[si]
        ok.update(src.reader.views(
            "readers_in_dir", {k: [k[1], src.blob(k[1]), k[2]] for k in ks},
            lambda k, src=src: _in_dir_names(k[1], src[k[1]], k[2]), code=code,
            prefetch=lambda miss, src=src: src.fetch([k[1] for k in miss])
            if isinstance(src, Sources) else None))
    found: dict[str, set[str]] = {}
    for si, p, path, checked in hits:
        if checked and not ok[(si, path, p)]:
            continue
        found.setdefault(p, set()).add(path)
    return {p: tuple(sorted(r)) for p, r in sorted(found.items())}


def _in_dir_names(path: str, text: bytes, p: str) -> bool:
    """Whether the text a reader scans names p's directory next to its file name (card 1410)."""
    if _python(path):
        text = code_text(text, written=not reads_repo(path, text)) or text
    rx = re.compile(rb"(?<![\w.-])" + re.escape(textio.encode_outside(p.rsplit("/", 2)[-2]))
                    + rb"[^\w\n]{1,8}" + re.escape(textio.encode_outside(p.rsplit("/", 1)[-1])) + rb"(?![\w-])")
    return rx.search(text) is not None


def _readers_by_path(changed: Sequence[str], sources: Iterable[Mapping[str, bytes]],
                     paths: Iterable[str] = ()) -> dict[str, tuple[str, ...]]:
    names: dict[str, list[str]] = {}
    for p in changed:
        name = p.rsplit("/", 1)[-1]
        if not name.startswith("__"):  # __init__.py and the like are named everywhere
            names.setdefault(name, []).append(p)
    if not names:
        return {}
    alt = b"|".join(re.escape(textio.encode_outside(n)) for n in sorted(names, key=len, reverse=True))
    # bounded so `a.sh` does not match `data.sh` or `a.sh.bak`; a trailing `.` ends a sentence
    rx = re.compile(rb"(?<![\w.-])(" + alt + rb")(?!\.?[\w-])")
    count: dict[str, int] = {}
    for q in paths:
        n = q.rsplit("/", 1)[-1]
        if n in names:
            count[n] = count.get(n, 0) + 1
    in_dir = {p: re.compile(rb"(?<![\w.-])" + re.escape(textio.encode_outside(p.rsplit("/", 2)[-2]))
                            + rb"[^\w\n]{1,8}" + re.escape(textio.encode_outside(p.rsplit("/", 1)[-1])) + rb"(?![\w-])")
              for ps in names.values() for p in ps if "/" in p and count.get(p.rsplit("/", 1)[-1], 0) > 1}
    found: dict[str, set[str]] = {}
    seen: set[tuple[str, bytes]] = set()  # base and head share most files: scan each once
    for src in sources:
        for path, text in src.items():
            if (path, text) in seen:
                continue
            seen.add((path, text))
            if path.endswith(".py") and rx.search(text):
                # a comment or docstring naming it is prose; in a file that builds no path
                # inside the repo, a dict key (a fixture tree) or a name joined onto a
                # parameter (`tmp_path / "README.md"`) is a file it writes (card 1410)
                text = code_text(text, written=not reads_repo(path, text)) or text
            for m in set(_named(alt, rx, text)):
                for p in names[textio.decode_outside(m)]:
                    if p != path and (p not in in_dir or in_dir[p].search(text)):
                        found.setdefault(p, set()).add(path)
    return {p: tuple(sorted(r)) for p, r in sorted(found.items())}


def scanners(changed: Sequence[str], sources: Mapping[str, bytes]) -> dict[str, tuple[str, ...]]:
    """Changed path -> Python files that walk or glob a repo directory it lies in (card 1410).

    A test that scans the tree (`SRC.rglob("*.py")`) reads a new module it never
    names or imports; see rco.ci.nodes.tree_scans.
    """
    from rco.core.sources import Sources
    if isinstance(sources, Sources):  # each file's scans kept by its blob id (card 1592)
        got = tree_scans_in(sources, [p for p in sources if _python(p)])
        scans = {p: v for p, v in got.items() if v}
        found: dict[str, tuple[str, ...]] = {}
        for p in changed:
            rs = tuple(sorted(f for f, sc in scans.items() if f != p and scanned(p, sc)))
            if rs:
                found[p] = rs
        return found
    return _scanners(changed, sources)


def _scanners(changed: Sequence[str], sources: Mapping[str, bytes]) -> dict[str, tuple[str, ...]]:
    from rco.core import memo
    # a file's scans depend on its text and on which repo paths its imports name (`pkg.__file__`),
    # so the branches of one plan, whose path sets mostly agree, share one answer per file
    fp = hashlib.sha1(textio.key_bytes("\0".join(sorted(sources)))).digest()
    scans = {path: s for path, text in sources.items() if path.endswith(".py")
             and (s := memo.cached("tree_scans", (path, text, fp),
                                   lambda path=path, text=text: tree_scans(path, text, sources)))}
    found: dict[str, tuple[str, ...]] = {}
    for p in changed:
        rs = tuple(sorted(f for f, s in scans.items() if f != p and scanned(p, s)))
        if rs:
            found[p] = rs
    return found
