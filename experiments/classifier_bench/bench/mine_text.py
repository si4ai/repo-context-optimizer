"""multi-language structured text for mined files and modules (Phase 2).

Same layout as the corpus rows (path / kind / files / definitions / imports / docs), built for every
language rco registers a code extractor for, not only Python, JS and Go. Definitions come from the rco
extractors; imports come from per-language line patterns; the doc is the first meaningful comment line.
"""
from __future__ import annotations

import ast
import re
from pathlib import PurePosixPath

from rco.core.model import SourceFile
from rco.registry import lang_of, pick


def split_ident(s: str) -> str:
    s = re.sub(r"[_.\-/]+", " ", s)
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", s)
    return s.lower()


CODE_LANGS = {"python", "js", "go", "java", "kotlin", "csharp", "rust", "c", "php", "ruby", "swift"}
_IMPORT = {
    "java": re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)", re.M),
    "kotlin": re.compile(r"^\s*import\s+([\w.]+)", re.M),
    "swift": re.compile(r"^\s*(?:@\w+\s+)?import\s+(?:\w+\s+)?([\w.]+)", re.M),
    "rust": re.compile(r"^\s*(?:pub\s+)?(?:use|extern\s+crate)\s+([\w:]+)", re.M),
    "c": re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', re.M),
    "csharp": re.compile(r"^\s*using\s+(?:static\s+)?([\w.]+)\s*;", re.M),
    "ruby": re.compile(r"^\s*require(?:_relative)?\s*\(?\s*['\"]([^'\"]+)['\"]", re.M),
    "php": re.compile(r"^\s*(?:use|require(?:_once)?|include(?:_once)?)\s*\(?\s*['\"]?\\\\?([\w\\\\/.]+)", re.M),
    "js": re.compile(r"""(?:require\(\s*|from\s+|import\s+)['"]([^'"]+)['"]"""),
    "python": re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", re.M),
}
_GO_BLOCK = re.compile(r"import\s*\(([^)]*)\)", re.S)
_GO_ONE = re.compile(r'import\s+(?:\w+\s+)?"([^"]+)"')
_QUOTED = re.compile(r'"([^"]+)"')
_SKIP_DOC = ("copyright", "licensed", "license", "permission", "spdx", "redistribution", "all rights", "package ", "import ", "use ",
             "#include", "using ", "namespace", "require", "<?php", "from ", "'use ", '"use ', "//go:", "# frozen", "#!/", "# -*-", "# coding", '"', "'", "type ", "func ", "class ", "def ", "public ", "private ", "@", "export ", "const ", "var ")


def imports_of(src: str, lang: str) -> list[str]:
    if lang == "go":
        specs = []
        for blk in _GO_BLOCK.findall(src):
            specs += _QUOTED.findall(blk)
        specs += _GO_ONE.findall(src)
    elif lang in _IMPORT:
        specs = [next((g for g in m if g), "") if isinstance(m, tuple) else m for m in _IMPORT[lang].findall(src)]
    else:
        specs = []
    out = []
    for s in specs:
        s = s.strip().replace("\\\\", ".")
        if s and s not in out:
            out.append(s)
    return out[:12]


def doc_of(src: str, path: str, lang: str) -> str:
    if lang == "python":
        try:
            d = ast.get_docstring(ast.parse(src)) or ""
        except (SyntaxError, ValueError, RecursionError):
            d = ""
        return d.strip().splitlines()[0][:160] if d.strip() else ""
    for line in src.splitlines()[:60]:
        s = line.strip().lstrip("/*#!-; ").strip().rstrip("*/").strip()
        if len(s) > 12 and not s.lower().startswith(_SKIP_DOC) and not s.endswith(("{", "(", ";", ":")) and not set(s) <= set("=-*_#/ "):
            return s[:160]
    return ""


def defs_of(path: str, data: bytes, lang: str) -> list[str]:
    try:
        nodes = pick(lang).extractor.extract(SourceFile(path, "x", data))
    except Exception:  # noqa: BLE001 - a file an extractor cannot read just has no definitions
        return []
    out: list[str] = []
    for n in nodes:
        for c in n.children:
            if c.name and c.name not in out:
                out.append(c.name)
    return out[:10]


def file_text(path: str, data: bytes, lang: str, defs: list[str] | None = None) -> str:
    src = data.decode("utf-8", errors="replace")
    d = defs_of(path, data, lang) if defs is None else defs
    return "\n".join([
        "path: " + split_ident(path), "kind: file", "files: ",
        "definitions: " + ", ".join(split_ident(n) for n in d),
        "imports: " + ", ".join(split_ident(n) for n in imports_of(src, lang)),
        "docs: " + doc_of(src, path, lang),
    ])


def module_text(dir_path: str, members: list[str], sources: dict[str, bytes], defs: dict[str, list[str]]) -> str:
    names = sorted(PurePosixPath(m).name for m in members)[:25]
    d, imp = [], []
    for m in sorted(members):
        d += [x for x in defs.get(m, []) if x not in d]
        src = sources[m].decode("utf-8", errors="replace")
        imp += [x for x in imports_of(src, lang_of(m)) if x not in imp]
    init = next((m for m in sorted(members) if PurePosixPath(m).stem in ("__init__", "index", "mod", "lib", "main", "doc")), None)
    doc = doc_of(sources[init].decode("utf-8", errors="replace"), init, lang_of(init)) if init else ""
    return "\n".join([
        "path: " + split_ident(dir_path), "kind: module",
        "files: " + ", ".join(split_ident(n) for n in names),
        "definitions: " + ", ".join(split_ident(n) for n in d[:15]),
        "imports: " + ", ".join(split_ident(n) for n in imp[:12]),
        "docs: " + doc,
    ])
