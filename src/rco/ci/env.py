"""The environment a pass record is keyed on, besides the git tree (card 1422).

The same tree can pass on one runtime and fail on another: Python 3.11 and
3.13, CPython and PyPy, glibc and musl, another resolved dependency set. A
record of a green tree (rco.ci.passed) therefore also carries a digest of
the environment the tests ran in, and `rco tests --passed` uses only records
whose digest is this run's digest.

The digest hashes an ordered set of components, each `NAME` or `KIND:ARG`:

- `os`, `arch`, `libc`: what Python's platform module reports for this runner.
- `cmd:ARGV`: the output (stdout and stderr) of a command, run without a
  shell in the working tree top, e.g. `cmd:node --version`.
- `env:NAME`: the value of an environment variable (unset is its own value).
- `file:PATH`: the bytes of a file under the working tree top, e.g. a lock
  file that the install writes and git does not keep.
- `lock:LANG`: the language's resolved dependencies. When one of its lock
  files is in the tree, the tree already keys them; otherwise its
  `installed` probes are hashed; with no such probe it is not detected.

The defaults are COMMON plus, for each language that has a test file in
the tree, its rco.lang.spec TestEnv: the runtime probes and `lock:LANG`
(docs/guide/test-environments.md has the table). rco.toml `[tests.env]`
`add` appends components; `components` replaces the whole list.

A component that cannot be read (a command that is missing, fails or times
out, a missing file, a language with no lock and no installed probe) makes
the environment not detected: the digest is None, the record says
`envnone`, and no record can skip or narrow a run in it.
"""
from __future__ import annotations

import hashlib
import os
import platform
import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Sequence

COMMON = ("os", "arch", "libc", "env:RCO_TESTS_LEG")
NONE = "none"  # the record's env tag when the environment is not detected
PROBE_TIMEOUT = 120  # seconds per cmd: probe
_PLAIN = ("os", "arch", "libc")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True, slots=True)
class Component:
    name: str
    sha: str | None  # sha256 prefix of what was read; None: not detected


@dataclass(frozen=True, slots=True)
class Env:
    components: tuple[Component, ...]

    @property
    def undetected(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.components if c.sha is None)

    @property
    def digest(self) -> str | None:
        """16 hex digits over every component, or None when one is not detected."""
        if self.undetected:
            return None
        body = "\n".join(f"{c.name}\t{c.sha}" for c in sorted(self.components, key=lambda c: c.name))
        return hashlib.sha256(body.encode()).hexdigest()[:16]

    @property
    def tag(self) -> str:
        """The record name's env part: the digest, or `none`."""
        return self.digest or NONE

    def to_obj(self) -> dict:
        return {"digest": self.digest, "undetected": list(self.undetected),
                "components": [{"name": c.name, "sha": c.sha} for c in self.components]}


def check_component(name: str) -> str:
    """Why a configured component is not one (empty when it is)."""
    if name in _PLAIN:
        return ""
    kind, sep, arg = name.partition(":")
    if not sep or kind not in ("cmd", "env", "file", "lock"):
        return "expected os, arch, libc, cmd:ARGV, env:NAME, file:PATH or lock:LANG"
    if not arg.strip():
        return f"{kind}: needs an argument"
    if kind == "lock":
        from rco.registry import LANGUAGES
        known = sorted(lang.name for lang in LANGUAGES if lang.test_env and lang.test_env.locks)
        return "" if arg in known else "lock: takes one of " + ", ".join(known)
    if kind == "env" and not _ENV_NAME.fullmatch(arg):
        return "env: takes one environment variable name"
    if kind == "cmd":
        try:
            shlex.split(arg)
        except ValueError as e:
            return f"cmd: does not split into words ({e})"
    return ""


def default_components(paths: Sequence[str]) -> tuple[str, ...]:
    """COMMON plus each tested language's TestEnv, for the paths of a tree."""
    from rco.registry import lang_of, pick
    out = list(COMMON)
    langs = sorted({lang_of(p) for p in paths if _is_test(p)} - {""})
    for name in langs:
        te = pick(name).test_env
        if te is None:
            continue
        out += te.runtime
        if te.locks:
            out.append(f"lock:{name}")
    return tuple(dict.fromkeys(out))


def _is_test(path: str) -> bool:
    from rco.ci.affected import is_test
    return is_test(path)


def components(repo: Path, paths: Sequence[str]) -> tuple[str, ...]:
    """The configured list: rco.toml [tests.env] components (or the defaults) plus add."""
    from rco.core import config
    cfg = config.load(repo)
    base = cfg.env_components if cfg.env_components is not None else default_components(paths)
    return tuple(dict.fromkeys((*base, *cfg.env_add)))


def detect(repo: Path, rev: str = "HEAD") -> Env:
    """The environment of this run, with the defaults for the tree at rev."""
    from rco.core import gitread
    from rco.core.config import worktree_top
    sha = gitread.resolve(repo, rev)
    paths = [e.path for e in gitread.ls_tree(repo, sha)]
    top = worktree_top(repo)
    return Env(tuple(Component(n, probe(n, top, paths)) for n in components(repo, paths)))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _run(argv: Sequence[str], cwd: Path) -> bytes | None:
    """A command's stdout and stderr, or None when it is missing, fails or times out."""
    try:
        p = subprocess.run(list(argv), cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL,
                           timeout=PROBE_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout + b"\0" + p.stderr if p.returncode == 0 else None


def _plain(name: str) -> str:
    if name == "os":
        return platform.system().lower()
    if name == "arch":
        return platform.machine().lower()
    lib, ver = platform.libc_ver()
    return f"{lib}-{ver}" if lib else NONE  # musl and non-Linux report no glibc


def probe(name: str, top: Path, paths: Sequence[str]) -> str | None:
    """One component's sha, or None when it is not detected."""
    if name in _PLAIN:
        return _sha(f"{name}={_plain(name)}".encode())
    kind, _, arg = name.partition(":")
    if kind == "cmd":
        out = _run(shlex.split(arg), top)
        return None if out is None else _sha(out)
    if kind == "env":
        val = os.environ.get(arg)
        return _sha(b"unset" if val is None else b"set=" + val.encode("utf-8", "surrogateescape"))
    if kind == "file":
        try:
            return _sha((top / arg).read_bytes())
        except OSError:
            return None
    if kind == "lock":
        return _lock(arg, top, paths)
    return None


def _lock(lang: str, top: Path, paths: Sequence[str]) -> str | None:
    from rco.registry import pick
    te = pick(lang).test_env
    if te is None:
        return None
    names = set(te.locks)
    found = sorted(p for p in paths if PurePosixPath(p).name in names)
    if found:
        return _sha(("tree\n" + "\n".join(found)).encode())  # the tree keys their contents
    if not te.installed:
        return None
    outs = [_run(shlex.split(c.partition(":")[2]), top) for c in te.installed]
    if any(o is None for o in outs):
        return None
    return _sha(b"\1".join(o for o in outs if o is not None))
