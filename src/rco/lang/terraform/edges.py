"""Edges of one Terraform or OpenTofu file, and the repo facts they need (rules in rco.lang.terraform)."""
from __future__ import annotations

import posixpath
import re
from typing import Mapping

from rco.core import textio
from rco.core.modules import dir_of
from rco.lang.facts import RepoFacts
from rco.lang.resolve_path import join_dir
from rco.lang.terraform.parse import attrs, blocks, is_test_file, is_tf, mask, unquote

_REF = re.compile(r"(?<![\w.-])(?:(var|local|module)\.([A-Za-z_][\w-]*)"
                  r"|(data|ephemeral)\.([A-Za-z_][\w-]*)\.([A-Za-z_][\w-]*)"
                  r"|([a-z][a-z0-9]*_[\w-]+)\.([A-Za-z_][\w-]*))")
_PATH_MODULE = re.compile(r"\$\{path\.module\}/([^\"$}\s]+)")
_LOCAL_SOURCE = ("./", "../")


def _addresses(text: str) -> list[str]:
    """The addresses one configuration file declares: var.X, local.X, module.X, data.T.N, T.N."""
    s = mask(text)
    out = []
    for b in blocks(s):
        lab = b.labels
        if b.type in ("variable", "module") and lab:
            out.append(f"{'var' if b.type == 'variable' else 'module'}.{lab[0]}")
        elif b.type == "resource" and len(lab) >= 2:
            out.append(f"{lab[0]}.{lab[1]}")
        elif b.type in ("data", "ephemeral") and len(lab) >= 2:
            out.append(f"{b.type}.{lab[0]}.{lab[1]}")
        elif b.type == "locals":
            out.extend(f"local.{k}" for k in attrs(s, b))
    return out


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Module directory -> address -> the configuration files that declare it."""
    decls: dict[str, dict[str, set[str]]] = {}
    for p in sorted(sources):
        if is_tf(p):
            d = decls.setdefault(dir_of(p), {})
            for a in _addresses(textio.decode_outside(sources[p], strip_bom=True)):
                d.setdefault(a, set()).add(p)
    if not decls:
        return {}
    return {"tf_decls": {d: {a: tuple(sorted(fs)) for a, fs in sorted(m.items())} for d, m in sorted(decls.items())}}


def module_files(d: str, paths: frozenset[str]) -> list[str]:
    """The configuration files of the module in directory d (not its subdirectories)."""
    return sorted(p for p in paths if is_tf(p) and dir_of(p) == d)


def _vars_files(d: str, paths: frozenset[str]) -> list[str]:
    """The variable files `terraform test` loads from directory d."""
    return sorted(p for p in paths if dir_of(p) == d
                  and (posixpath.basename(p) == "terraform.tfvars" or p.endswith(".auto.tfvars")))


def module_under_test(path: str) -> str:
    """The module a test file runs against: a file in `tests/` tests the directory above it."""
    d = dir_of(path)
    if posixpath.basename(d) == "tests":
        return dir_of(d)
    return d


def _local_module(here: str, source: str, paths: frozenset[str]) -> list[str]:
    src = unquote(source)
    if not src.startswith(_LOCAL_SOURCE):
        return []  # a registry, git or archive source: outside the repo
    d = join_dir(here, src.rstrip("/"))
    return module_files(d or ".", paths) if d is not None else []


def edges(path: str, text: str, f: RepoFacts) -> set[str]:
    s = mask(text)
    here = dir_of(path)
    hits: set[str] = set()
    if is_test_file(path):
        root = module_under_test(path)
        hits.update(module_files(root, f.paths))
        hits.update(_vars_files(root, f.paths))
        if dir_of(path) != root:
            hits.update(_vars_files(dir_of(path), f.paths))
        for b in blocks(s):
            for mb in blocks(s, b.open + 1, b.end - 1) if b.type == "run" else ():
                if mb.type == "module" and "source" in (a := attrs(s, mb)):
                    hits.update(_local_module(root, a["source"], f.paths))
        return hits
    if not is_tf(path):
        return hits  # a .tfvars file names nothing
    for b in blocks(s):
        if b.type == "module" and "source" in (a := attrs(s, b)):
            hits.update(_local_module(here, a["source"], f.paths))
    decls = f.tf_decls.get(here, {})
    for m in _REF.finditer(s.nc):
        if m.group(1):
            key = f"{m.group(1)}.{m.group(2)}"
        elif m.group(3):
            key = f"{m.group(3)}.{m.group(4)}.{m.group(5)}"
        else:
            key = f"{m.group(6)}.{m.group(7)}"
        hits.update(decls.get(key, ()))
    for m in _PATH_MODULE.finditer(s.nc):
        p = join_dir(here, m.group(1))
        if p is not None and p in f.paths:
            hits.add(p)
    return hits


def calls(body: str) -> set[str]:
    """Terraform declares no functions, so a body calls nothing."""
    return set()


def externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """non-local Terraform module and required_providers sources."""
    s = mask(text)
    out: set[str] = set()
    for b in blocks(s):
        if b.type == "module":
            src = attrs(s, b).get("source", "")
            val = unquote(src) if src else ""
            if val and not val.startswith(_LOCAL_SOURCE):
                out.add(val)
        elif b.type == "terraform":
            for sb in blocks(s, b.open + 1, b.end - 1):
                if sb.type == "required_providers":
                    for raw in attrs(s, sb).values():
                        m = re.search(r'source\s*=\s*"([^"]+)"', raw)
                        if m:
                            out.add(m.group(1))
    return out
