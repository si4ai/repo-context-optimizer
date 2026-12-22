"""Repository tree-walk and glob scan detection for pytest node selection."""
from __future__ import annotations

import ast
import fnmatch
import posixpath
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence, cast

from rco.ci.nodes.model import _SCAN_HINT, _main_guard, _targets
from rco.ci.nodes.parser import _hosted, _module_aliases, _outside, _statements
from rco.core import textio
from rco.core.reader import BaseReader

_SCAN_ATTRS = {"rglob": None, "glob": None, "iterdir": "*", "walk": "*"}
_SCAN_FUNCS = {"walk", "listdir", "scandir"}  # os.*
_GLOB_FUNCS = {"glob", "iglob"}  # glob.*


@dataclass(frozen=True, slots=True)
class Scan:
    key: str  # the unit (as parse cuts it) that walks the tree
    root: str  # repo-relative directory it walks ("" is the repo root)
    pattern: str  # file-name pattern ("*" for every file)


def _join(base: str | None, part: str) -> str | None:
    if base is None:
        return None
    out = posixpath.normpath(posixpath.join(base, part)) if part else base
    return None if out == ".." or out.startswith("../") or out.startswith("/") else ("" if out == "." else out)


def _up(p: str | None, k: int = 1) -> str | None:
    for _ in range(k):
        if p is None or p == "":
            return None  # above the repo
        p = p.rsplit("/", 1)[0] if "/" in p else ""
    return p


def _fname(f: ast.AST) -> str:
    return getattr(f, "id", getattr(f, "attr", ""))


def _repo_path(e: ast.AST, here: str, env: Mapping[str, str]) -> str | None:
    """The repo-relative path e evaluates to, or None when it is not one (or unknown)."""
    if isinstance(e, ast.Name):
        return here if e.id == "__file__" else env.get(e.id)
    if isinstance(e, ast.Attribute):
        if e.attr == "__file__" and isinstance(e.value, ast.Name):
            return env.get("__file__:" + e.value.id)  # an imported in-repo module (_modules)
        if e.attr == "parent":
            return _up(_repo_path(e.value, here, env))
        return None
    if isinstance(e, ast.Subscript) and isinstance(e.value, ast.Attribute) and e.value.attr == "parents" \
            and isinstance(e.slice, ast.Constant) and isinstance(e.slice.value, int):
        return _up(_repo_path(e.value.value, here, env), e.slice.value + 1)
    if isinstance(e, ast.BinOp) and isinstance(e.op, ast.Div):
        base = _repo_path(e.left, here, env)
        r = e.right
        if isinstance(r, ast.Constant) and isinstance(r.value, str):
            return _join(base, r.value)
        sub = _repo_path(r, here, env) if base is not None else None
        return None if sub is None else _join(base, sub)
    if isinstance(e, ast.Call):
        f, name = e.func, _fname(e.func)
        if isinstance(f, ast.Attribute) and name in ("resolve", "absolute", "expanduser", "joinpath"):
            p = _repo_path(f.value, here, env)
            for a in e.args if name == "joinpath" else ():
                p = _join(p, a.value) if isinstance(a, ast.Constant) and isinstance(a.value, str) else None
            return p
        if name in ("cwd", "getcwd"):
            return ""
        if name in ("Path", "PurePath", "PosixPath"):
            p: str | None = ""
            for a in e.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    p = _join(p, a.value)
                else:
                    sub = _repo_path(a, here, env)
                    p = None if sub is None else (sub if p == "" else _join(p, sub))
            return p
        if name in ("dirname", "abspath", "realpath", "normpath") and e.args:
            p = _repo_path(e.args[0], here, env)
            return _up(p) if name == "dirname" else p
        if name == "join" and e.args and isinstance(f, ast.Attribute) and _fname(f.value) == "path":
            p = _repo_path(e.args[0], here, env)
            for a in e.args[1:]:
                p = _join(p, a.value) if isinstance(a, ast.Constant) and isinstance(a.value, str) else None
            return p
        if name == "str" and len(e.args) == 1:
            return _repo_path(e.args[0], here, env)
    return None


def _env(stmts: Iterable[ast.AST], here: str, env: dict[str, str]) -> dict[str, str]:
    """env plus every simple `name = <repo path>` assignment under stmts, in order."""
    env = dict(env)
    for s in stmts:
        for n in ast.walk(s):
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
                tgts = n.targets if isinstance(n, ast.Assign) else [n.target]
                p = _repo_path(n.value, here, env)
                for t in tgts:
                    if isinstance(t, ast.Name):
                        if p is None:
                            env.pop(t.id, None)
                        else:
                            env[t.id] = p
    return env


def _split_glob(pat: str) -> tuple[str, str]:
    """`src/**/*.py` -> ("src", "*.py"): the fixed directory, then the file-name pattern."""
    parts = pat.split("/")
    fixed = []
    for part in parts[:-1]:
        if any(c in part for c in "*?["):
            break
        fixed.append(part)
    return "/".join(fixed), parts[-1] or "*"


def _scans_in(node: ast.AST, here: str, env: Mapping[str, str]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for n in ast.walk(node):
        if not isinstance(n, ast.Call):
            continue
        f, name = n.func, _fname(n.func)
        if isinstance(f, ast.Attribute) and name in _SCAN_ATTRS and not (
                isinstance(f.value, ast.Name) and f.value.id in ("os", "glob")):
            root = _repo_path(f.value, here, env)
            if root is None:
                continue
            pat = _SCAN_ATTRS[name]
            if pat is None:
                a = n.args[0] if n.args else None
                pat = a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else "*"
            sub, pat = _split_glob(pat)
            out.append((_join(root, sub) or "", pat))
        elif name in _SCAN_FUNCS and isinstance(f, ast.Attribute) and _fname(f.value) == "os":
            a = n.args[0] if n.args else None
            root = ("" if a is None else _join("", a.value) if isinstance(a, ast.Constant)
                    and isinstance(a.value, str) else _repo_path(a, here, env))
            if root is not None:
                out.append((root, "*"))
        elif name in _GLOB_FUNCS and n.args and (isinstance(f, ast.Name) or _fname(getattr(f, "value", f)) == "glob"):
            a = n.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                sub, pat = _split_glob(a.value)
                out.append((_join("", sub) or "", pat))
            elif isinstance(a, ast.Call) and _fname(a.func) == "join" and a.args:
                root = _repo_path(a.args[0], here, env)
                rest = [x.value for x in a.args[1:] if isinstance(x, ast.Constant) and isinstance(x.value, str)]
                if root is not None:
                    sub, pat = _split_glob("/".join(rest) if len(rest) == len(a.args) - 1 else "*")
                    out.append((_join(root, sub) or "", pat))
    return [(r, p) for r, p in out if r is not None]


def _cut(tree: ast.Module) -> list[tuple[str, ast.AST]]:
    """(unit key, node) as parse cuts a module (the docstring and entry point left out)."""
    out: list[tuple[str, ast.AST]] = []
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((f"def:{stmt.name}", stmt))
        elif isinstance(stmt, ast.ClassDef):
            for m in stmt.body:
                key = (f"def:{stmt.name}.{m.name}" if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                       else f"class:{stmt.name}")
                out.append((key, m))
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)) or _main_guard(stmt):
            continue
        elif (names := _targets(stmt)) is not None:
            out.append(("assign:" + ",".join(names), stmt))
        else:
            out.append(("module", stmt))
    return out


def _modules(tree: ast.Module, paths: Iterable[str]) -> dict[str, str]:
    """`__file__:<alias>` -> repo path of each top-level import of an in-repo module
    (`Path(pkg.__file__).parent`); paths: the repo's files."""
    have = paths if isinstance(paths, (set, frozenset, Mapping)) else set(paths)
    out: dict[str, str] = {}
    for stmt in tree.body:
        pairs: list[tuple[str, str]] = []
        if isinstance(stmt, ast.Import):
            pairs = [(a.asname or a.name.split(".")[0], a.name if a.asname else a.name.split(".")[0])
                     for a in stmt.names]
        elif isinstance(stmt, ast.ImportFrom) and stmt.module and not stmt.level:
            pairs = [(a.asname or a.name, f"{stmt.module}.{a.name}") for a in stmt.names]
        for alias, dotted in pairs:
            d = dotted.replace(".", "/")
            for cand in (f"{pre}{d}{suf}" for pre in ("", "src/", "lib/") for suf in ("/__init__.py", ".py")):
                if cand in have:
                    out["__file__:" + alias] = cand
                    break
    return out


class TreeReader(BaseReader):
    """The view of a Python file that is the directories it walks or globs: tree_scans as [key, root, pattern]."""

    name = "tree_scans"
    code = ("rco.ci.affected", __package__)

    def parts(self, sources, path, fp="", src=None):
        return [path, sources.blob(path), fp]

    def build(self, path, data, fp="", src=None):  # src: the repo's paths, to resolve `pkg.__file__`
        return [[x.key, x.root, x.pattern] for x in tree_scans(path, data, src or ())]


def tree_scans_in(src: Mapping[str, bytes], paths: Iterable[str]) -> dict[str, list[Scan]]:
    """path -> tree_scans(path, src[path], src), each kept by its blob id when src is a Sources
    (card 1592), so a file the store holds is not read. rco.ci.affected.scanners shares the values."""
    from rco.core.sources import Sources, paths_key
    paths = list(paths)
    if not isinstance(src, Sources):
        return {p: tree_scans(p, src[p], src) for p in paths}
    got = src.reader.like(TreeReader).get(src, paths, fp=paths_key(src), src=src)
    return {p: [Scan(*x) for x in v] for p, v in cast("dict[str, list]", got).items()}


def tree_scans(path: str, text: bytes, paths: Iterable[str] = ()) -> list[Scan]:
    """The directories in the repo a Python file walks or globs, by unit.
    paths: the repo's files, to resolve `pkg.__file__` of an imported module."""
    if not _SCAN_HINT.search(text):
        return []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return []
    env = _env([s for s in tree.body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                             ast.ClassDef))], path, _modules(tree, paths))
    out: list[Scan] = []
    for key, node in _cut(tree):
        local = _env(node.body, path, env) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else env
        out += [Scan(key, r, p) for r, p in _scans_in(node, path, local)]
    return out


def reads_repo(path: str, text: bytes) -> bool:
    """Whether a Python file builds a path inside the repo (from `__file__`, `Path("x")`,
    `Path.cwd()`) and so may read a file it names; a file that only builds paths from
    its arguments (`tmp_path / "README.md"`) names files it writes, not ours."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return True
    env = _env([s for s in tree.body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                             ast.ClassDef))], path, {})
    if env:
        return True
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and _repo_path(n, path, env) is not None:
            return True
        if isinstance(n, ast.Call) and _fname(n.func) == "open" and n.args \
                and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
            return True
        if isinstance(n, ast.Name) and n.id == "__file__" or isinstance(n, ast.Attribute) and n.attr == "__file__":
            return True
    return False


def scanned(path: str, scans: Iterable[Scan]) -> list[Scan]:
    """The scans that see a changed path (it lies under the root and matches the pattern)."""
    name = path.rsplit("/", 1)[-1]
    return [s for s in scans if (s.root == "" or path.startswith(s.root + "/"))
            and fnmatch.fnmatchcase(name, s.pattern)]

