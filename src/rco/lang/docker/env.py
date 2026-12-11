"""`probe:docker`: the base images a run's container can come from (rco.ci.env, cards 1422 and 1432).

Outside a container (rco.ci.env.container() is `none`) the value is a fixed
`not in a container`, so a repo with a deploy Dockerfile keeps its
environment detected on a plain runner. In a container, every image ref the
tree's Dockerfiles (each FROM that is not an earlier stage or `scratch`)
and Compose files (each service `image` with no `build`) name is read:

- a ref with `@sha256:` is pinned: the ref is its identity;
- a ref with a tag or nothing is resolved to a digest by `crane digest`,
  `skopeo inspect` or `docker buildx imagetools inspect`, the first that
  answers;
- a ref with a variable a global ARG default does not fill, or one no tool
  resolves, is not detected, and so every test runs.

When the tests run through containers (the CI config, top-level Makefile
or a test file names docker, podman, buildah, kaniko or testcontainers, as
for the `rco tests` rule), the images are read outside a container too, and
the engine and Compose versions join them (card 1430):
`docker version --format {{.Server.Version}}`, and
`docker compose version --short` when a Compose file is in the tree. A
version no command gives is not detected, and so every test runs.

The files are those git tracks in the working tree; files under fixture and
vendored directories do not count, as for the language defaults.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Callable, Sequence

from rco.core import textio
from rco.lang.docker.parse import flags, instructions, is_compose, is_docker, pairs, substitute, yaml_load

_DIGEST = re.compile(rb"sha256:[0-9a-f]{64}")
NOT_IN_CONTAINER = b"not in a container"
_RESOLVERS: tuple[Callable[[str], list[str]], ...] = (
    lambda ref: ["crane", "digest", ref],
    lambda ref: ["skopeo", "inspect", "--format", "{{.Digest}}", f"docker://{ref}"],
    lambda ref: ["docker", "buildx", "imagetools", "inspect", ref],
)


def dockerfile_refs(text: str) -> list[str]:
    """The external images a Dockerfile's FROM lines name, global ARG defaults filled in."""
    args: dict[str, str] = {}
    stages: set[str] = set()
    out: list[str] = []
    seen_from = False  # an ARG after the first FROM is a stage's own
    for ins in instructions(text):
        if ins.word == "ARG" and not seen_from:
            args.update((k, v) for k, v in pairs(ins.args) if v)
        if ins.word != "FROM":
            continue
        seen_from = True
        _opts, words = flags(ins.args)
        if not words:
            continue
        ref = substitute(words[0], args)
        known = ref.lower() in stages  # FROM an earlier stage of this file
        if len(words) >= 3 and words[1].lower() == "as":
            stages.add(words[2].lower())
        if known or ref == "scratch":
            continue
        out.append(ref)
    return out


def compose_refs(text: str) -> list[str]:
    """The images a Compose file's services pull (a service that builds is left out)."""
    doc = yaml_load(text)
    services = doc.get("services") if isinstance(doc, dict) else None
    if not isinstance(services, dict):
        return []
    return [str(s["image"]) for s in services.values()
            if isinstance(s, dict) and s.get("image") and not s.get("build")]


def refs(top: Path, paths: Sequence[str], skip: Callable[[str], bool]) -> list[str]:
    """Every image ref the docker files among paths name, sorted and unique."""
    found: set[str] = set()
    for p in paths:
        if not is_docker(p) or skip(p):
            continue
        try:
            text = textio.decode_outside(textio.read_outside(top / p), strip_bom=True)
        except OSError:
            continue
        found.update(compose_refs(text) if is_compose(p) else dockerfile_refs(text))
    return sorted(found)


def identity(ref: str, run: Callable[[Sequence[str]], bytes | None]) -> str | None:
    """`REF@sha256:...` for a pinned ref, `REF sha256:...` once resolved, else None."""
    if "$" in ref:
        return None
    if "@sha256:" in ref:
        return ref
    for argv in _RESOLVERS:
        out = run(argv(ref))
        m = _DIGEST.search(out or b"")
        if m:
            return f"{ref} {textio.decode_outside(m.group(0))}"
    return None


def tracked(top: Path) -> list[str] | None:
    """The files git tracks in the working tree (a file list, not a probe output)."""
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=top, capture_output=True,
                             stdin=subprocess.DEVNULL, timeout=60, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return [textio.decode_outside(p) for p in out.split(b"\0") if p]


ENGINE = ["docker", "version", "--format", "{{.Server.Version}}"]
COMPOSE = ["docker", "compose", "version", "--short"]


def tests_use_containers(top: Path, names: Sequence[str]) -> bool:
    """The CI config, top-level Makefile or a test file names a container tool (rco.registry ci_infra)."""
    from rco.ci.affected import is_ci, is_test
    from rco.ci.env import not_source
    from rco.registry import pick
    rx = re.compile(textio.encode_outside(pick("docker").ci_infra))
    for p in names:
        if not (is_ci(p) or (is_test(p) and not not_source(p))):
            continue
        try:
            if rx.search((top / p).read_bytes()):
                return True
        except OSError:
            continue
    return False


def probe(top: Path, run: Callable[[Sequence[str]], bytes | None]) -> bytes | None:
    """The bytes probe:docker hashes, or None when a base image or a version is not detected."""
    from rco.ci.env import NONE, container, not_source
    inside = container() != NONE
    names = tracked(top)
    if names is None:
        return None if inside else NOT_IN_CONTAINER
    uses = tests_use_containers(top, names)
    if not inside and not uses:
        return NOT_IN_CONTAINER  # a deploy image: the tests do not run in it
    ids = []
    for ref in refs(top, names, not_source):
        got = identity(ref, run)
        if got is None:
            return None
        ids.append(got)
    out = textio.key_bytes("images\n" + "\n".join(ids))
    if not uses:
        return out
    engine = run(ENGINE)
    if engine is None:
        return None
    out += b"\nengine " + engine.strip()
    if any(is_compose(p) and not not_source(p) for p in names):
        compose = run(COMPOSE)
        if compose is None:
            return None
        out += b"\ncompose " + compose.strip()
    return out
