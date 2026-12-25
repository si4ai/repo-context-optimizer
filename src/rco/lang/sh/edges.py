"""Import edges of one shell or PowerShell file, and the repo facts they need (rules in rco.lang.sh)."""
from __future__ import annotations

import posixpath
import re
from typing import Mapping

from rco.lang.engine import scan
from rco.lang.facts import RepoFacts, _norm
from rco.core.modules import dir_of

# a test script: a bats file, test_x.sh, x_test.sh
TEST_PATTERNS = ("name:*.bats", "name:test_*.sh", "name:*_test.sh", "name:*.Tests.ps1", "name:*.tests.ps1")

_SH_SOURCE = re.compile(r"(?:^|[;&|]\s*|\bthen\s+|\bdo\s+)[ \t]*(?:source|\.)[ \t]+(?P<arg>\S)",
                        re.M)
# a script run by path: `bash x.sh`, `sh -e ./x.sh`, `./scripts/x.sh`; not `bash -c` and not a bare `x.sh`
_SH_RUN = re.compile(
    r"""(?:^|[;&|]\s*|\bthen\s+|\bdo\s+|\belse\s+)[ \t]*"""
    r"""(?:(?:bash|sh|zsh|dash|ksh)[ \t]+(?:-(?![A-Za-z]*c)[A-Za-z]+[ \t]+)*|(?=["']?(?:\.{1,2}/|\$)))(?P<arg>\S)""", re.M)
_PS_SOURCE = re.compile(r"(?:^|;)[ \t]*(?:\.[ \t]+|Import-Module[ \t]+(?:-Name[ \t]+)?)(?P<arg>\S)",
                        re.M | re.I)
_BATS_LOAD = re.compile(r"(?:^|[;&|]\s*)[ \t]*load[ \t]+(?P<arg>\S)", re.M)


def _shell_word(text: str, i: int) -> str:
    """The shell word starting at i: quotes and $( ... ) may hold spaces."""
    out, depth, q = [], 0, ""
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text) and not q == "'":
            out.append(text[i:i + 2])
            i += 2
            continue
        if q:
            if ch == q and depth == 0:
                q = ""
            elif text.startswith("$(", i) and q == '"':
                depth += 1
            elif ch == ")" and depth:
                depth -= 1
            out.append(ch)
            i += 1
            continue
        if text.startswith("$(", i):
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
        elif ch in "\"'" and depth == 0:
            q = ch
        elif ch in " \t\r\n;|&" and depth == 0:
            break
        out.append(ch)
        i += 1
    return "".join(out)


_SH_DIR_PREFIX = re.compile(
    r"""^["']?(?:\$\(\s*dirname\s+["']?\$(?:0|\{?BASH_SOURCE(?:\[0\])?\}?)["']?\s*\)|"""
    r"""\$\{BASH_SOURCE(?:\[0\])?%/\*\}|\$\{0%/\*\}|\$\{?(?:SCRIPT_DIR|SCRIPTDIR|HERE|DIR|BASEDIR)\}?|"""
    r"""\$PSScriptRoot|\$\{PSScriptRoot\})["']?[/\\]""", re.I)


def _target(path: str, arg: str, f: RepoFacts, suffixes: tuple[str, ...]) -> str | None:
    """The repo file a literal script argument names, tried from the file's directory and the root."""
    rel_to_file = False
    stripped = _SH_DIR_PREFIX.sub("", arg)
    if stripped != arg:
        rel_to_file, arg = True, stripped
    arg = arg.replace('"', "").replace("'", "").replace("\\", "/")
    if not arg or "$" in arg or "`" in arg or arg.startswith("/"):
        return None
    here = dir_of(path)
    cands = [posixpath.join("" if here == "." else here, arg)]
    if not rel_to_file:
        cands.append(arg)
    for c in cands:
        c = _norm(c)
        if c is None:
            continue
        for sfx in suffixes:
            if c + sfx in f.paths:
                return c + sfx
    return None


def _sh(path: str, text: str, f: RepoFacts, ps: bool) -> set[str]:
    s = scan(text, "sh")
    hits: set[str] = set()
    rx = _PS_SOURCE if ps else _SH_SOURCE
    for m in rx.finditer(s.nc):
        if s.code[m.start("arg")] == " ":
            continue
        arg = _shell_word(s.nc, m.start("arg")).rstrip(";")
        hit = _target(path, arg, f, ("", ".sh", ".ps1", ".psm1"))
        if hit:
            hits.add(hit)
    if not ps:
        for m in _SH_RUN.finditer(s.nc):
            if s.code[m.start("arg")] == " ":
                continue
            arg = _shell_word(s.nc, m.start("arg")).rstrip(";")
            if arg.strip("\"'").endswith((".sh", ".bash")):
                hit = _target(path, arg, f, ("",))
                if hit:
                    hits.add(hit)
        # bats `load 'helper'` resolves .bash/.sh relative to the .bats dir or test_helper/
        if path.endswith(".bats"):
            for m in _BATS_LOAD.finditer(s.nc):
                if s.code[m.start("arg")] == " ":
                    continue
                arg = _shell_word(s.nc, m.start("arg")).rstrip(";")
                hit = _target(path, arg, f, ("", ".bash", ".sh")) or _target(path, "test_helper/" + arg.strip("\"'"), f, ("", ".bash", ".sh"))
                if hit:
                    hits.add(hit)
    return hits


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """Shell reads no manifest: every edge comes from the file itself."""
    return {}


def edges(path: str, text: str, f: RepoFacts) -> set[str]:
    """Import edges of a shell or PowerShell file."""
    return _sh(path, text, f, ps=path.endswith(".ps1"))


def calls(body: str) -> set[str]:
    """Command words a shell function body runs."""
    return set(re.findall(r"(?:^|[\s;|&(`])([\w.:-]+)(?=\s|$|;)", body, re.M))


def _sh_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """external modules named by powershell `Import-Module` that resolve to no repo file."""
    if not path.lower().endswith((".ps1", ".psm1", ".psd1")):
        return set()
    s = scan(text, "sh")
    out: set[str] = set()
    for m in _PS_SOURCE.finditer(s.nc):
        if s.code[m.start("arg")] == " ":
            continue
        if "import-module" not in m.group(0).lower():
            continue
        arg = _shell_word(s.nc, m.start("arg")).rstrip(";").strip("\"'")
        if not arg or arg.startswith((".", "/", "\\", "$")) or "/" in arg or "\\" in arg:
            continue
        if _target(path, arg, f, ("", ".ps1", ".psm1")) is None:
            out.add(arg)
    return out
