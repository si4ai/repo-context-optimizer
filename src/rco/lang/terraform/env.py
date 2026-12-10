"""What Terraform and OpenTofu tests depend on beyond the tree (rco.ci.env, card 1422).

`cmd:terraform version -json` keys the CLI version and platform; the
`TF_CLI_ARGS*`, `TF_VAR_*`, `TF_WORKSPACE` and `TF_CLI_CONFIG_FILE`
variables key what a run is given. `.terraform.lock.hcl` keys the providers
when every module a test file runs against has one (projects); else the
providers are not detected and the tests run.

`probe:terraform` keys the modules the configuration loads from outside the
tree. Local sources (`./`, `../`) are in the tree. A registry module with an
exact `version` and a git source pinned to a full commit (`?ref=<40 hex>`)
are their own identity. Any other remote source (a version range, a branch
or tag, an archive URL) is keyed by `.terraform/modules/modules.json`, which
`terraform init` writes in the directory it ran in (each test root, else the
tree root). With such a source and no modules.json, it is not detected, and
the tests run. A tree whose sources are all local or pinned gives a fixed
value.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Sequence

from rco.core import textio
from rco.core.modules import dir_of
from rco.lang.terraform.parse import attrs, blocks, is_test_file, is_tf, mask, unquote

_EXACT = re.compile(r"^=?\s*v?\d+\.\d+\.\d+(?:[-+][\w.+-]*)?$")
_SHA_REF = re.compile(r"[?&]ref=[0-9a-f]{40}(?:&|$)")
LOCAL_ONLY = b"modules: local or pinned"


def projects(paths: Sequence[str]) -> set[str]:
    """The module directories test files run against ('' is the root), for the per-module lock."""
    from rco.lang.terraform.edges import module_under_test
    out = set()
    for p in paths:
        if is_test_file(p):
            r = module_under_test(p)
            out.add("" if r == "." else r)
    return out


def module_sources(text: str) -> list[tuple[str, str]]:
    """(source, version) of each module block in one configuration file."""
    s = mask(text)
    out = []
    for b in blocks(s):
        if b.type == "module":
            a = attrs(s, b)
            if "source" in a:
                out.append((unquote(a["source"]), unquote(a.get("version", ""))))
    return out


def pinned(source: str, version: str) -> bool:
    """A source in the tree, or one fixed to a single release or commit."""
    if source.startswith(("./", "../")):
        return True
    if "?ref=" in source or "&ref=" in source:
        return bool(_SHA_REF.search(source))
    if "::" in source or "://" in source or source.startswith(("git@", "github.com/", "bitbucket.org/")):
        return False  # a git, archive or bucket source without a commit pin
    return bool(version) and bool(_EXACT.match(version))  # a registry module


def probe(top: Path, run: Callable[[Sequence[str]], bytes | None]) -> bytes | None:
    """The bytes probe:terraform hashes, or None when a remote module is not detected."""
    from rco.ci.env import not_source
    from rco.lang.docker.env import tracked
    names = tracked(top)
    if names is None:
        return None
    loose = False
    for p in names:
        if not is_tf(p) or not_source(p):
            continue
        try:
            text = textio.decode_outside(textio.read_outside(top / p), strip_bom=True)
        except OSError:
            continue
        if any(not pinned(src, ver) for src, ver in module_sources(text)):
            loose = True
            break
    if not loose:
        return LOCAL_ONLY
    roots = sorted(projects(names)) or [""]
    parts = []
    for r in roots:
        try:
            data = (top / r / ".terraform" / "modules" / "modules.json").read_bytes()
        except OSError:
            return None
        parts.append(textio.key_bytes(f"{r or '.'}\n") + data)
    return b"modules\n" + b"\n".join(parts)
