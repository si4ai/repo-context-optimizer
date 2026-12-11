"""The Python part of the test environment digest (rco.ci.env, card 1422).

`probe:python` runs SCRIPT in each interpreter the tests may run in: the
`python` on PATH (`python3` when there is no `python`, as on stock Debian
and Ubuntu), and every virtual environment kept in the working tree top
(`.venv`, `venv`, `.tox/*`, `.nox/*`), where uv, tox and nox run tests. The
script prints, for that interpreter:

- the implementation, version and flags (`-O`, `PYTHONOPTIMIZE` among them);
- the installed distributions the project can import: the closure of the
  project's declared requirements (pyproject.toml, setup.cfg,
  requirements*.txt, Pipfile), the project itself, and every pytest plugin,
  as name==version, so an unrelated `pip install` does not rerun the tests.
  A project with none of those files keys, in an interpreter outside the
  tree, the closure of what its files import (card 1438), with editable
  installs, plugins (entry points) and pytest; an import that loads a
  module by a name in a string, an in-tree venv, or a pyproject.toml this
  interpreter cannot parse lists every distribution;
- every `.pth` file and `sitecustomize` / `usercustomize` module (code that
  runs at startup), by content;
- the files of each editable install and each PYTHONPATH directory outside
  the working tree (the tree keys the ones inside it), by path, size and
  modification time, so a sibling package edited in place does not skip.

An interpreter that is missing or whose script fails makes the component
not detected: the tests run.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Sequence

from rco.core import textio

Run = Callable[[Sequence[str]], "bytes | None"]

# in-tree virtual environments, relative to the working tree top
VENVS = (".venv", "venv", ".tox/*", ".nox/*")

SCRIPT = r'''
import hashlib, json, os, re, site, sys
import urllib.parse
import importlib.metadata as md
import importlib.util
top = os.path.realpath(os.getcwd())
out = [sys.implementation.name, sys.version, repr(tuple(sys.flags))]
def norm(n):
    return re.sub(r"[-_.]+", "-", n).lower()
def req_name(s):
    m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", s)
    return norm(m.group(1)) if m else None
def inside(p):
    p = os.path.realpath(p)
    return p == top or p.startswith(top + os.sep)
dists = {}
for d in md.distributions():
    n = d.metadata["Name"]
    if n and norm(n) not in dists:
        dists[norm(n)] = d
def editable_dir(d):
    try:
        info = json.loads(d.read_text("direct_url.json") or "null")
    except ValueError:
        return None
    if not info or not info.get("dir_info", {}).get("editable"):
        return None
    url = info.get("url", "")
    if not url.startswith("file://"):
        return None
    # a file URL names a path; on Windows `file:///C:/x/y` is the drive path C:/x/y, not /C:/x/y
    path = urllib.parse.unquote(urllib.parse.urlparse(url).path)
    if os.name == "nt" and re.match(r"/[A-Za-z]:", path):
        path = path[1:]
    return path
roots, declared = set(), False
def toml(path):
    try:
        import tomllib
    except ImportError:
        return None
    with open(path, "rb") as f:
        return tomllib.load(f)
def add_reqs(items):
    for s in items or ():
        if isinstance(s, str):
            n = req_name(s)
            if n:
                roots.add(n)
pp = os.path.join(top, "pyproject.toml")
if os.path.isfile(pp):
    data = toml(pp)
    if data is None:
        declared = None
    else:
        proj = data.get("project", {})
        if proj.get("name") or proj.get("dependencies") or proj.get("optional-dependencies"):
            declared = True
        if proj.get("name"):
            roots.add(norm(proj["name"]))
        add_reqs(proj.get("dependencies"))
        for v in (proj.get("optional-dependencies") or {}).values():
            add_reqs(v)
        for v in (data.get("dependency-groups") or {}).values():
            add_reqs(v)
            declared = True
        poetry = data.get("tool", {}).get("poetry", {})
        groups = [poetry.get("dependencies"), poetry.get("dev-dependencies")]
        groups += [g.get("dependencies") for g in (poetry.get("group") or {}).values()]
        for g in groups:
            if g:
                declared = True
                roots.update(norm(k) for k in g if k.lower() != "python")
        if poetry.get("name"):
            roots.add(norm(poetry["name"]))
cfg = os.path.join(top, "setup.cfg")
if declared is not None and os.path.isfile(cfg):
    import configparser
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(cfg, encoding="utf-8")
    except configparser.Error:
        declared = None
    else:
        if cp.has_option("metadata", "name"):
            roots.add(norm(cp.get("metadata", "name")))
            declared = True
        if cp.has_option("options", "install_requires"):
            add_reqs(cp.get("options", "install_requires").splitlines())
            declared = True
        if cp.has_section("options.extras_require"):
            for _, v in cp.items("options.extras_require"):
                add_reqs(v.splitlines())
def req_file(path, seen):
    path = os.path.realpath(path)
    if path in seen or not os.path.isfile(path):
        return
    seen.add(path)
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.split(" #")[0].strip()
            if line.startswith(("-r", "--requirement")):
                req_file(os.path.join(os.path.dirname(path), line.split(None, 1)[-1].split("=", 1)[-1].strip()), seen)
            elif line and not line.startswith(("#", "-")):
                add_reqs([line])
if declared is not None:
    seen = set()
    for base in (top, os.path.join(top, "requirements")):
        if os.path.isdir(base):
            for name in sorted(os.listdir(base)):
                if name.endswith(".txt") and (base != top or name.startswith("requirements")):
                    declared = True
                    req_file(os.path.join(base, name), seen)
    pf = os.path.join(top, "Pipfile")
    if os.path.isfile(pf):
        data = toml(pf)
        if data is None:
            declared = None
        else:
            declared = True
            for k in ("packages", "dev-packages"):
                roots.update(norm(n) for n in (data.get(k) or {}))
def file_line(p):
    # a path under the interpreter's prefix reads relative to it: two venvs
    # with the same packages and hooks probe the same
    shown = p
    for name, pre in (("<prefix>", sys.prefix), ("<base>", sys.base_prefix)):
        if p.startswith(pre + os.sep):
            shown = name + p[len(pre):]
            break
    with open(p, "rb") as f:
        return shown + " " + hashlib.sha256(f.read()).hexdigest()
# a tree that declares no requirements: the distributions its imports name
DYNAMIC = re.compile(r"import_module\s*\(|__import__\s*\(|pytest_plugins|entry_points\s*\(|iter_entry_points|load_entry_point")
IMPORT = re.compile(r"^[ \t]*(?:>>>[ \t]*)?(?:from[ \t]+([A-Za-z_][\w.]*)[ \t]+import\b|import[ \t]+([^\n#;]+))", re.M)
PLUGIN_OPT = re.compile(r"(^|[\s\"'=])-p[\s\"']*[A-Za-z_]|required_plugins")
SCAN_SKIP = {".git", "__pycache__", ".tox", ".nox", ".venv", "venv", "node_modules", ".mypy_cache", ".pytest_cache", ".eggs"}
def scan_imports():
    """The top-level module names the tree's Python, doctest and text files import,
    or None when one loads modules by a name in a string (rco cannot list them)."""
    names = set()
    for dirpath, dirnames, filenames in os.walk(top):
        dirnames[:] = sorted(x for x in dirnames if x not in SCAN_SKIP and not x.endswith(".egg-info")
                             and not os.path.isfile(os.path.join(dirpath, x, "pyvenv.cfg")))
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            if fn in ("pytest.ini", ".pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml", "conftest.py"):
                try:
                    with open(p, encoding="utf-8", errors="replace") as f:
                        if PLUGIN_OPT.search(f.read()):
                            return None
                except OSError:
                    return None
            if not fn.endswith((".py", ".pyi", ".pyx", ".rst", ".md", ".txt")):
                continue
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                return None
            if fn.endswith((".py", ".pyx")) and DYNAMIC.search(text):
                return None
            for m in IMPORT.finditer(text):
                if m.group(1):
                    names.add(m.group(1).split(".")[0])
                else:
                    for part in m.group(2).split(","):
                        w = part.strip().split()
                        if w and re.fullmatch(r"[A-Za-z_][\w.]*", w[0]):
                            names.add(w[0].split(".")[0])
    return names
def module_place(mod):
    """Where an import no distribution provides resolves: the tree, the standard
    library, missing, or a file elsewhere (by content)."""
    if mod in getattr(sys, "stdlib_module_names", ()) or mod in sys.builtin_module_names:
        return "stdlib"
    try:
        spec = importlib.util.find_spec(mod)
    except Exception:
        return "unreadable"
    if spec is None:
        return "missing"
    origin = spec.origin if spec.origin and os.path.isfile(spec.origin) else None
    places = [origin] if origin else list(spec.submodule_search_locations or ())
    if places and all(inside(x) for x in places):
        return "tree"
    if origin:
        return file_line(origin)
    return "at " + " ".join(sorted(os.path.realpath(x) for x in places))
editables = {}
for n, d in dists.items():
    e = editable_dir(d)
    if e:
        editables[n] = e
        if inside(e):
            roots.add(n)
for n, d in dists.items():
    if any(ep.group == "pytest11" for ep in d.entry_points):
        roots.add(n)
imports = None
if declared is False and not inside(sys.prefix):
    # the shared interpreter: only what the tree imports. An in-tree venv
    # (.venv, .tox/*) is this project's own, so all it holds was put there for it
    imports = scan_imports()
    if imports is not None:
        roots.update(n for n, e in editables.items())
        for n, d in dists.items():
            if any(ep.group not in ("console_scripts", "gui_scripts") for ep in d.entry_points):
                roots.add(n)  # a plugin: found by entry point, not by an import
        by_module = md.packages_distributions() if hasattr(md, "packages_distributions") else None
        if by_module is None:
            imports = None
if declared or imports is not None:
    roots.add("pytest")
    unmapped = []
    for mod in sorted(imports or ()):
        found = [norm(x) for x in by_module.get(mod, ())]
        roots.update(x for x in found if x in dists)
        if not any(x in dists for x in found):
            unmapped.append(mod)
    want, todo = set(), sorted(roots)
    while todo:
        n = todo.pop()
        if n in want:
            continue
        want.add(n)
        d = dists.get(n)
        for r in (d.requires or []) if d else []:
            m = req_name(r)
            if m and m not in want:
                todo.append(m)
    names = sorted(want)
    if imports is None:
        out.append("closure")
    else:
        out.append("no manifest: closure of the tree's imports")
        for mod in unmapped:
            out.append("import " + mod + " " + module_place(mod))
else:
    names = sorted(dists)
    out.append("every distribution: a module loaded by name" if declared is False
               else "unreadable manifest: every distribution")
for n in names:
    d = dists.get(n)
    out.append(n + "==" + (d.version if d else "MISSING"))
sites = []
for s in list(site.getsitepackages() if hasattr(site, "getsitepackages") else []) + [site.getusersitepackages()]:
    if s not in sites and os.path.isdir(s):
        sites.append(s)
extra_dirs = set()
for s in sites:
    for name in sorted(os.listdir(s)):
        if name.endswith(".pth"):
            p = os.path.join(s, name)
            out.append(file_line(p))
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith(("#", "import ", "import\t")):
                        q = os.path.join(s, line)
                        if os.path.isdir(q) and not inside(q) and not any(os.path.realpath(q) == os.path.realpath(x) for x in sites):
                            extra_dirs.add(os.path.realpath(q))
for mod in ("sitecustomize", "usercustomize"):
    try:
        spec = importlib.util.find_spec(mod)
    except (ImportError, ValueError):
        spec = None
    if spec and spec.origin and os.path.isfile(spec.origin):
        out.append(mod + " " + file_line(spec.origin))
for n in names:
    e = editables.get(n)
    if e and os.path.isdir(e) and not inside(e):
        extra_dirs.add(os.path.realpath(e))
for p in os.environ.get("PYTHONPATH", "").split(os.pathsep):
    if p and os.path.isdir(p) and not inside(p):
        extra_dirs.add(os.path.realpath(p))
SKIP = {".git", "__pycache__", ".tox", ".nox", ".venv", "venv", "node_modules", ".mypy_cache", ".pytest_cache"}
for root in sorted(extra_dirs):
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(x for x in dirnames if x not in SKIP)
        for fn in sorted(filenames):
            if fn.endswith((".pyc", ".pyo")):
                continue
            p = os.path.join(dirpath, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            h.update(("%s %d %d\n" % (os.path.relpath(p, root), st.st_size, st.st_mtime_ns)).encode("utf-8", "surrogateescape"))
    out.append("dir " + root + " " + h.hexdigest())
sys.stdout.write("\n".join(out) + "\n")
'''


def interpreters(top: Path) -> list[str]:
    """The in-tree virtual environment interpreters, as paths relative to top."""
    found = []
    for pattern in VENVS:
        for venv in sorted(top.glob(pattern)):
            for rel in ("bin/python", "Scripts/python.exe"):
                if (venv / rel).is_file():
                    found.append((venv / rel).relative_to(top).as_posix())
                    break
    return found


def probe(top: Path, run: Run) -> bytes | None:
    """The bytes the digest hashes for Python, or None when an interpreter fails."""
    first = run(["python", "-c", SCRIPT])
    label = "python"
    if first is None:
        first, label = run(["python3", "-c", SCRIPT]), "python3"
    if first is None:
        return None
    parts = [b"PATH " + textio.key_bytes(label) + b"\n" + first]
    for rel in interpreters(top):
        out = run([str(top / rel), "-c", SCRIPT])
        if out is None:
            return None
        parts.append(textio.key_bytes(rel) + b"\n" + out)
    return b"\1".join(parts)
