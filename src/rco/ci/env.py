"""The environment a pass record is keyed on, besides the git tree (card 1422).

The same tree can pass on one runtime and fail on another: Python 3.11 and
3.13, CPython and PyPy, glibc and musl, another resolved dependency set. A
record of a green tree (rco.ci.passed) therefore also carries a digest of
the environment the tests ran in, and `rco tests --passed` uses only records
whose digest is this run's digest.

The digest hashes an ordered set of components, each `NAME` or `KIND:ARG`:

- `os`, `arch`, `libc`: what Python's platform module reports for this runner.
- `os_version`: the macOS and Windows versions, and `/etc/os-release`
  `ID` and `VERSION_ID` (the distribution and its release). The kernel
  (`platform.release()`) is not part of it: GitHub's pull_request and
  merge_group jobs often land on different kernel builds of the same
  image, which would otherwise keep a pass record from skipping. An
  image upgrade that changes `VERSION_ID` under the same `runs-on` label
  still changes the digest.
- `container`: the container image this run is in. `RCO_CONTAINER_IMAGE`, when
  set and not empty, names it and must carry an image digest (`sha256:`); a
  tag alone (`python:3.12`) can name a new image with the same text, so it
  is not an identity. Otherwise, inside a container (`/.dockerenv`,
  `/run/.containerenv`, the `container` variable, a container runtime in
  PID 1's cgroup, or `/etc/hostname` mounted from a runtime's directory) the image id comes from
  podman's `/run/.containerenv`; with none the component is not detected.
  Outside a container the value is `none`, which is a value: the run stays
  detected.
- `cmd:ARGV`: the output (stdout and stderr) of a command, run without a
  shell in the working tree top, e.g. `cmd:node --version`. Go's
  `go: downloading` progress lines on stderr are dropped: a first run that
  fills the module cache prints them and a second does not. The working
  tree's absolute path reads as `<top>`, so two checkouts of one tree agree.
- `env:NAME`: the value of an environment variable. Unset is its own value,
  and an empty value counts as unset, as the tools that read them do
  (`RUSTFLAGS=` and no `RUSTFLAGS` build the same). A NAME with `*` is a
  pattern (`env:CARGO_PROFILE_*`): every variable whose name matches and
  whose value is not empty, by name and value; none is a value too.
- `file:PATH`: the bytes of a file under the working tree top, e.g. a lock
  file that the install writes and git does not keep.
- `probe:LANG`: the language's own probe (rco.lang.spec TestEnv.probe), for
  an environment one command line cannot read; the function gets the
  working tree top and the command runner `cmd:` uses. `probe:docker`
  hashes the base images the tree's Dockerfiles and Compose files name,
  when the run is in a container (rco.lang.docker.env).
- `lock:LANG`: the language's resolved dependencies. When one of its lock
  files is at the tree root (the root manifest's own lock, or a workspace's
  one lock; a lock in a fixture or one sub-package is not it), the tree
  already keys them. A language whose lock is per project (Gradle, NuGet:
  TestEnv.projects) needs one in every project directory instead. Otherwise
  its `installed` probes (or its `installed_probe` function, which reads the
  set where one command cannot: JavaScript's node_modules, Bundler's
  vendor/bundle, Maven, NuGet restore, SwiftPM) are hashed; with no such
  probe it is not detected.

The defaults are COMMON plus, for each language that has a source file or a
manifest in the tree (test file names vary: Rust's inline tests, Django's
tests.py; files under fixture and vendored directories do not count), its
rco.lang.spec TestEnv: the runtime probes and `lock:LANG`
(docs/guide/test-environments.md has the table). rco.toml `[tests.env]`
`add` appends components; `components` replaces the whole list.

A component that cannot be read (a command that is missing, fails or times
out, a missing file, a language with no lock and no installed probe) makes
the environment not detected: the digest is None, the record says
`envnone`, and no record can skip or narrow a run in it.
"""
from __future__ import annotations

import fnmatch
import hashlib
import os
import platform
import posixpath
import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Sequence

from rco.core import textio

# TZ and the locale change what date, collation and text tests see in every language
COMMON = ("os", "arch", "libc", "os_version", "container", "env:RCO_TESTS_LEG", "env:TZ", "env:LC_ALL",
          "env:LANG")
NONE = "none"  # the record's env tag when the environment is not detected
PROBE_TIMEOUT = 120  # seconds per cmd: probe
_PLAIN = ("os", "arch", "libc", "os_version", "container")
IMAGE_VAR = "RCO_CONTAINER_IMAGE"  # the image, pinned by digest; set by the generated workflow
# a container runtime in PID 1's cgroup (a host's init is `/` or `/init.scope`)
_CGROUP_MARKS = re.compile(r"docker|kubepods|libpod|crio|containerd|/lxc")
# the files a runtime bind-mounts into a container from its own directory; a host
# that runs containers lists their mounts too, but never on these mount points
_MOUNTED = ("/etc/hostname", "/etc/hosts", "/etc/resolv.conf")
_MOUNT_SOURCE = re.compile(r"/docker/containers/|/overlay-containers/|/kubelet/pods/|/containerd/")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_ENV_NAME = re.compile(r"[A-Za-z_*][A-Za-z0-9_*]*")  # `*` matches any run of name characters
_GO_DOWNLOADING = re.compile(rb"^go: downloading .*(\n|$)", re.M)
# directories whose files are data for the tests, not the project's languages
_NOT_SOURCE = frozenset(("fixtures", "fixture", "testdata", "test_data", "__fixtures__",
                         "__snapshots__", "vendor", "third_party", "node_modules"))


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
        return hashlib.sha256(textio.key_bytes(body)).hexdigest()[:16]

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
    if not sep or kind not in ("cmd", "env", "file", "lock", "probe"):
        return "expected os, arch, libc, os_version, container, cmd:ARGV, env:NAME, file:PATH, lock:LANG or probe:LANG"
    if not arg.strip():
        return f"{kind}: needs an argument"
    if kind == "lock":
        from rco.registry import LANGUAGES
        known = sorted(lang.name for lang in LANGUAGES if lang.test_env and lang.test_env.locks)
        return "" if arg in known else "lock: takes one of " + ", ".join(known)
    if kind == "probe":
        from rco.registry import LANGUAGES
        known = sorted(lang.name for lang in LANGUAGES if lang.test_env and lang.test_env.probe)
        return "" if arg in known else "probe: takes one of " + ", ".join(known)
    if kind == "env" and not _ENV_NAME.fullmatch(arg):
        return "env: takes one environment variable name, or a pattern with *"
    if kind == "cmd":
        try:
            shlex.split(arg)
        except ValueError as e:
            return f"cmd: does not split into words ({e})"
    return ""


def default_components(paths: Sequence[str]) -> tuple[str, ...]:
    """COMMON plus the TestEnv of each language in the tree, for the paths of a tree."""
    from rco.registry import pick
    out = list(COMMON)
    locked: list[object] = []  # Java and Kotlin share one TestEnv: one lock: component reads it
    for name in tree_languages(paths):
        te = pick(name).test_env
        if te is None:
            continue
        out += te.runtime
        if te.locks and not any(te is seen for seen in locked):
            locked.append(te)
            out.append(f"lock:{name}")
    return tuple(dict.fromkeys(out))


def tree_languages(paths: Sequence[str]) -> list[str]:
    """The languages with a source file or a manifest (TestEnv languages only)
    outside fixture and vendored directories."""
    import fnmatch
    from rco.registry import LANGUAGES, lang_of
    found: set[str] = set()
    with_env = [lang for lang in LANGUAGES if lang.test_env is not None]
    for p in paths:
        parts = PurePosixPath(p).parts
        if _NOT_SOURCE.intersection(parts[:-1]):
            continue
        found.add(lang_of(p))
        base = parts[-1] if parts else ""
        for lang in with_env:
            names = (*lang.manifests, *(lang.build_files or ()))
            if any(fnmatch.fnmatchcase(base, n) for n in names):
                found.add(lang.name)
    from rco.registry import pick
    return sorted(n for n in found - {""} if pick(n).test_env is not None)


def not_source(path: str) -> bool:
    """A file under a fixture or vendored directory: test data, not the project's own."""
    return bool(_NOT_SOURCE.intersection(PurePosixPath(path).parts[:-1]))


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
    if p.returncode != 0:
        return None
    out = p.stdout + b"\0" + _GO_DOWNLOADING.sub(b"", p.stderr)
    for path in sorted({str(cwd), os.path.realpath(cwd)}, key=len, reverse=True):
        out = out.replace(os.fsencode(path), b"<top>")
    return out


def _read(path: str) -> str | None:
    """A host file's text, or None when it is missing or unreadable."""
    try:
        return textio.decode_outside(textio.read_outside(path))
    except OSError:
        return None


def in_container() -> bool:
    """Whether this run is inside a container, from the usual markers."""
    if _read("/.dockerenv") is not None or _read("/run/.containerenv") is not None:
        return True
    if os.environ.get("container"):
        return True
    if _CGROUP_MARKS.search(_read("/proc/1/cgroup") or ""):
        return True
    for line in (_read("/proc/self/mountinfo") or "").splitlines():
        f = line.split()
        if len(f) > 4 and f[4] in _MOUNTED and _MOUNT_SOURCE.search(f[3]):
            return True
    return False


def container() -> str | None:
    """The container component's value: `none`, the image identity, or None when
    this run is in a container whose image rco cannot read."""
    named = os.environ.get(IMAGE_VAR, "").strip()
    if named:
        return f"image={named}" if _DIGEST.search(named) else None
    if not in_container():
        return NONE
    fields = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', _read("/run/.containerenv") or "", re.M))
    image_id = fields.get("imageid", "")
    if re.fullmatch(r"(sha256:)?[0-9a-f]{64}", image_id):
        return f"imageid={image_id}"
    image = fields.get("image", "")
    return f"image={image}" if _DIGEST.search(image) else None


def os_version() -> str:
    """The OS release this run is on: macOS and Windows versions, and the
    Linux distribution from /etc/os-release. The kernel is not included."""
    rel = dict(re.findall(r'^(ID|VERSION_ID)="?([^"\n]*)"?$', _read("/etc/os-release") or "", re.M))
    return " ".join((platform.mac_ver()[0], platform.win32_ver()[1],
                     rel.get("ID", ""), rel.get("VERSION_ID", "")))


def _plain(name: str) -> str | None:
    if name == "container":
        return container()
    if name == "os":
        return platform.system().lower()
    if name == "arch":
        return platform.machine().lower()
    if name == "os_version":
        return os_version()
    lib, ver = platform.libc_ver()
    return f"{lib}-{ver}" if lib else NONE  # musl and non-Linux report no glibc


def probe(name: str, top: Path, paths: Sequence[str]) -> str | None:
    """One component's sha, or None when it is not detected."""
    if name in _PLAIN:
        val = _plain(name)
        return None if val is None else _sha(textio.key_bytes(f"{name}={val}"))
    kind, _, arg = name.partition(":")
    if kind == "cmd":
        out = _run(shlex.split(arg), top)
        return None if out is None else _sha(out)
    if kind == "env" and "*" in arg:
        hits = sorted((k, v) for k, v in os.environ.items() if v and fnmatch.fnmatchcase(k, arg))
        return _sha(b"pattern\n" + b"".join(textio.encode_outside(f'{k}={v}\n') for k, v in hits))
    if kind == "env":
        val = os.environ.get(arg)
        return _sha(b"unset" if not val else b"set=" + textio.encode_outside(val))
    if kind == "file":
        try:
            return _sha((top / arg).read_bytes())
        except OSError:
            return None
    if kind == "lock":
        return _lock(arg, top, paths)
    if kind == "probe":
        from rco.registry import pick
        te = pick(arg).test_env
        if te is None or te.probe is None:
            return None
        out = te.probe(top, lambda argv: _run(argv, top))
        return None if out is None else _sha(out)
    return None


def _lock(lang: str, top: Path, paths: Sequence[str]) -> str | None:
    from rco.registry import pick
    te = pick(lang).test_env
    if te is None:
        return None
    found = _tree_locks(te, paths)
    if found:
        return _sha(textio.key_bytes("tree\n" + "\n".join(found)))  # the tree keys their contents
    if te.installed_probe is not None:
        out = te.installed_probe(top, lambda argv: _run(argv, top), paths)
        return None if out is None else _sha(out)
    if not te.installed:
        return None
    outs = [_run(shlex.split(c.partition(":")[2]), top) for c in te.installed]
    if any(o is None for o in outs):
        return None
    return _sha(b"\1".join(o for o in outs if o is not None))


def _tree_locks(te, paths: Sequence[str]) -> list[str]:
    """The lock files that key a language's resolved set, or none: a lock at the
    root, or for a per-project lock (te.projects) one in every project."""
    dirs = te.projects(paths) if te.projects else set()
    if not dirs:
        return sorted(p for p in paths if p in te.locks)  # at the root only
    locks = {d: sorted(p for p in paths if posixpath.dirname(p) == d and posixpath.basename(p) in te.locks)
             for d in dirs}
    if not all(locks.values()):
        return []  # a project without its own lock: the tree does not key its set
    return sorted(p for found in locks.values() for p in found)
