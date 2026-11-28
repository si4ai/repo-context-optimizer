"""Shell and PowerShell: the code contract, import edges and the call rule.

Edges: `source x` and `. x` with a literal path, relative to the file's
directory or the repo root ($(dirname "$0"), $SCRIPT_DIR and similar prefixes
are read as the file's directory). PowerShell: `. $PSScriptRoot/x` and
`Import-Module` with a relative path. A function body calls the command
words it runs; `name()` at the start of a line declares name.
"""
from __future__ import annotations

import re

from rco.lang.sh.edges import _sh, index
from rco.lang.sh.extract import SH_EXT, ShellExtractor
from rco.lang.spec import Language


def _sh_edges(path: str, text: str, f) -> set[str]:
    return _sh(path, text, f, ps=path.endswith(".ps1"))


def calls(body: str) -> set[str]:
    return set(re.findall(r"(?:^|[\s;|&(`])([\w.:-]+)(?=\s|$|;)", body, re.M))


LANGUAGE = Language(
    name="sh", exts=SH_EXT, extractor=ShellExtractor(), index=index, edges=_sh_edges,
    decls=(r"^[ \t]*function\s+{n}\b", r"^[ \t]*{n}\s*\(\s*\)"), calls=calls,
    fn_words={"sh": "function ", "powershell": "function "}, paren_decl=True,
    nocase_exts=(".ps1", ".psm1"),
)
