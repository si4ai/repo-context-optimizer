"""Output fingerprints for shared code (`[[tests.fingerprint]]` in rco.toml).

Shared code (a scanner, a parser, a renderer) is reached by every test of every
consumer, so the direct set for a change to it is most of the suite, even for a
refactor that changes no output. A fingerprint is the repo's own command that
prints a JSON object of keys to hashes of that code's output over the repo's
inputs (one key per language, format or plugin). rco runs it on the BASE tree
and on the HEAD tree and compares:

- no key changed: only the shared code's own tests run (`own`);
- some keys changed: `own`, the selected tests that name a changed key, and the
  selected tests that name no key at all (they may read any output);
- the command fails, prints something else, or the change touches a file
  outside `paths`: no narrowing.

`entry` names what the command runs (`scan`). When given, a change narrows only
when everything it changed is reached from an entry and nothing outside the
entry's code reaches it except through an entry: a helper the scanner shares
with other code (its output is not in the hashes) runs the usual selection.

A selected test names a key when its path or its text holds the key as a whole
token (`kotlin`, not `kotlinx`). `--cautious` never narrows by fingerprint: the
hashes cover only the inputs the command reads.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from rco.core import gitread, textio
from rco.core.reader import GitSource
from rco.core.config import Fingerprint
from rco.core.modules import glob_regex
from rco.core.output import Exit, UsageError

TIMEOUT = 600  # seconds for one run of a fingerprint command


@dataclass(frozen=True)
class Result:
    keys: tuple[str, ...]  # every key the command printed, at BASE or HEAD
    changed: tuple[str, ...]  # keys whose hash differs (or that one side lacks)
    own: tuple[str, ...]  # the own globs of the fingerprint that applied


def applies(fp: Fingerprint, changed: Sequence[str], tests: set[str]) -> bool:
    """Every changed file is shared code of fp, or a test of fp's own."""
    paths = [glob_regex(g) for g in fp.paths]
    own = [glob_regex(g) for g in fp.own]
    code = [p for p in changed if not any(r.fullmatch(p) for r in own)]
    return bool(code) and all(any(r.fullmatch(p) for r in paths) for p in code) and \
        not any(p in tests for p in code)


def _argv(command: Sequence[str]) -> list[str]:
    """A command that starts with `rco` runs this same rco (not whichever is on PATH, and
    not the tree's own), without the working directory on its import path."""
    if command and command[0] == "rco":
        return [sys.executable, "-P", "-m", "rco", *command[1:]]
    return list(command)


def _env(command: Sequence[str]) -> dict[str, str] | None:
    """For an `rco` command, PYTHONPATH is where this rco is: a relative PYTHONPATH of the
    caller would otherwise point into the tree being measured."""
    if not command or command[0] != "rco":
        return None
    return {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2])}


def hashes(repo: Path, sha: str, command: Sequence[str]) -> dict[str, str] | None:
    """Run command in a copy of sha's tree; its JSON object of str to str, or None."""
    try:
        ents = [e for e in gitread.ls_tree(repo, sha) if e.mode != gitread.MODE_SUBMODULE]
        with tempfile.TemporaryDirectory(prefix="rco-fp-") as tmp:
            GitSource(repo).materialize({e.path: e.blob for e in ents}, Path(tmp),
                                        {e.path: e.mode for e in ents})
            p = subprocess.run(_argv(command), cwd=tmp, capture_output=True, timeout=TIMEOUT,
                               env=_env(command))
    except (OSError, subprocess.SubprocessError, UsageError) as e:
        textio.Output.stderr(f'rco tests: fingerprint {shlex.join(command)} at {sha[:12]} failed ({type(e).__name__}); not narrowing')
        return None
    if p.returncode != 0:
        textio.Output.stderr(f'rco tests: fingerprint {shlex.join(command)} at {sha[:12]} exited {p.returncode}; not narrowing')
        return None
    try:
        out = json.loads(p.stdout)
    except ValueError:
        out = None
    if not isinstance(out, dict) or not out or not all(
            isinstance(k, str) and k and isinstance(v, str) for k, v in out.items()):
        textio.Output.stderr(f'rco tests: fingerprint {shlex.join(command)} at {sha[:12]} did not print a JSON object of keys to hashes; not narrowing')
        return None
    return out


def covered(fp: Fingerprint, changed: Sequence[str], base_src: Mapping[str, bytes],
            head_src: Mapping[str, bytes]) -> bool:
    """With fp.entry: every changed name is the entries' own code, and no other
    code reaches a changed name except through an entry."""
    if not fp.entry:
        return True
    from rco.ci.nodes import Module, _import_path, _reach, _root, change, parse, taint
    roots = frozenset(_root(q) for q in head_src if q.endswith(".py"))
    names: set[str] = set()
    seed_from: dict[str, set[str]] = {}  # a private changed name -> its module
    for p in changed:
        if not p.endswith(".py"):
            continue  # an own test
        c = change(base_src.get(p), head_src.get(p), roots)
        if c.opaque or c.fixtures:
            return False
        names |= c.names
        for n in c.names:
            if n.startswith("_") and not n.startswith("__"):
                seed_from.setdefault(n, set()).add(_import_path(p, roots) or "")
    pats = [glob_regex(g) for g in fp.paths]
    mods = {q: m for q, src in head_src.items() if q.endswith(".py") and (m := parse(src, roots))}
    shared = [u for q, m in mods.items() if any(r.fullmatch(q) for r in pats) for u in m.units.values()]
    inside = {id(u): u for u in shared if set(u.binds) & set(fp.entry)}
    grew = True
    while grew:  # what the entries run, within the shared code
        grew = False
        used = set().union(*(u.uses for u in inside.values())) if inside else set()
        for u in shared:
            if id(u) not in inside and _reach(u.binds) & used:
                inside[id(u)] = u
                grew = True
    own = {b for u in inside.values() for b in _reach(u.binds)}
    if not names or not _reach(names) <= own:
        return False
    paths = list(mods)
    rest = [Module({k: u for k, u in mods[q].units.items() if id(u) not in inside}, mods[q].opaque)
            for q in paths]
    dotted = [_import_path(q, roots) for q in paths]
    # the entries' own callers reach the change through an entry, which is what the
    # hashes measure: follow only the other changed names, past everything inside
    entries = _reach(fp.entry)
    return not (taint(names - entries, rest, dotted=dotted, seed_from=seed_from) - own)


def compare(fps: Sequence[Fingerprint], repo: Path, base: str, head: str,
            changed: Sequence[str], tests: set[str],
            base_src: Mapping[str, bytes] = {}, head_src: Mapping[str, bytes] = {}) -> Result | None:
    """The first fingerprint that covers the whole change, run at base and head."""
    for fp in fps:
        if not applies(fp, changed, tests) or not covered(fp, changed, base_src, head_src):
            continue
        a, b = hashes(repo, base, fp.command), hashes(repo, head, fp.command)
        if a is None or b is None:
            return None
        keys = sorted(a.keys() | b.keys())
        return Result(tuple(keys), tuple(k for k in keys if a.get(k) != b.get(k)), fp.own)
    return None


def narrow(res: Result, nodes: Sequence[str], texts: Mapping[str, bytes]) -> tuple[str, ...]:
    """The node IDs to keep (see the module docstring)."""
    from rco.ci.nodes import key_hits
    own = [glob_regex(g) for g in res.own]
    keep: dict[str, bool] = {}
    for n in nodes:
        f = n.split("::", 1)[0]
        if f in keep:
            continue
        if any(r.fullmatch(f) for r in own):
            keep[f] = True
        elif not res.changed:
            keep[f] = False
        else:
            text = f + "\n" + textio.decode_outside(texts.get(f, b''))
            keep[f] = key_hits(res.changed, text) or not key_hits(res.keys, text)
    return tuple(n for n in nodes if keep[n.split("::", 1)[0]])


def settings(args) -> dict:
    """The JSON the helper (rco.ci.fingerprint_run) reads, from `rco fingerprint`'s arguments."""
    return {"path": args.path, "call": args.call, "fields": [f for f in args.fields.split(",") if f],
            "keys_from": args.keys_from, "keys": args.keys, "dir": args.dir,
            "source_strings": getattr(args, "source_strings", getattr(args, "py_strings", False)),
            "generate": args.generate, "seed": args.seed,
            "pieces": json.loads(args.pieces_json), "max_pieces": args.max_pieces}


@dataclass(frozen=True)
class Hashes:
    """The report of `rco fingerprint`: key -> sha256."""
    by_key: Mapping[str, str]

    def to_obj(self) -> dict:
        return dict(self.by_key)

    def to_markdown(self) -> str:
        return "\n".join(f"- {k}: {v}" for k, v in sorted(self.by_key.items()))

    def exit_code(self) -> Exit:
        return Exit.OK


def compute(args, repo: Path) -> Hashes:
    """`rco fingerprint`: the hashes of args.call's output, one per key, over the corpus,
    measured on the code under args.path of repo. The JSON object it prints is what
    `[[tests.fingerprint]]` reads. The helper runs isolated (`-I`) from its file, so the
    measured code is imported fresh, never this process's own rco. An error in the
    function is an internal error (exit 3), which `rco tests` reads as: do not narrow."""
    if ":" not in args.call:
        raise UsageError("--call is MODULE:FUNCTION")
    if not args.keys and not args.keys_from:
        raise UsageError("give at least one --key or --keys-from")
    helper = Path(__file__).with_name("fingerprint_run.py")
    p = subprocess.run([sys.executable, "-I", str(helper), json.dumps(settings(args))],
                       cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        lines = [ln.strip() for ln in textio.decode_outside(p.stderr).splitlines() if ln.strip()]
        last = lines[-1] if lines else f"exit {p.returncode}"
        # a --call that names no module or function is a usage error, not an internal one
        if last.startswith(("ModuleNotFoundError:", "ImportError:", "AttributeError:")) \
                or last.endswith("is not a callable") or last == "ValueError: Empty module name":
            where = " ".join(f"--path {d}" for d in args.path) or "no --path"
            raise UsageError(f"--call {args.call}: {last} ({where}; --path DIR puts the code "
                             "under DIR first on the import path). example: rco fingerprint "
                             "--call operator:concat --key a --generate 3")
        raise RuntimeError(f"{args.call} failed (exit {p.returncode}): {last}")
    return Hashes(json.loads(p.stdout))
