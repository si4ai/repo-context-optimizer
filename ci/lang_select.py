"""Narrow the tests `rco tests` selects to the languages a change can reach.

`rco tests` matches names, not types, so an edit inside one language's
folder (`src/rco/lang/kotlin/`) or the shared scanner reaches every
extractor through the registry and selects nearly the whole suite. This
module, run by ci/run_selected_tests.py on card pull requests, drops the
selected tests of languages the change cannot reach. It only removes
tests from rco's answer; it never adds one, and the fold's full-suite run
is unchanged.

A test's owner is its language package: `tests/lang/<pkg>/...` and
`tests/test_registry_<pkg>.py`. Every other test is neutral. A changed
path is one of:

- owned: under `src/rco/lang/<pkg>/`, `tests/lang/<pkg>/`,
  `tests/fixtures/select/<pkg>/` or `tests/test_registry_<pkg>.py`. It
  keeps its own package's tests and those of every package whose files
  reach it through imports inside `src/rco/lang` (KNOWN_REACH lists the
  ones that do today; tests/test_lang_select.py fails on a new one).
- lexer: the scanner. A `src/rco/lang/<pkg>/lex.py` (a language's rules),
  `src/rco/lang/lexkit.py` (what they are made of), or an edit to
  `src/rco/lang/engine.py` that only touches what `scan` runs. The
  scanner's output (both masks, comment spans and brace depth) is
  fingerprinted per package over that package's fixtures and test
  strings, with BASE's code and with HEAD's, on the same inputs. Only
  packages whose fingerprint differs keep their tests, plus the engine's
  own tests (ENGINE_TESTS). Neutral tests stay only when some
  fingerprint differs. A fingerprint that cannot be computed runs every
  test (fail closed).
- shared lang: any other `src/rco/lang/*.py` (engine helpers such as
  `norm` included). It keeps the tests of the packages that import it.
- anything else: no narrowing, rco's answer stands.
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

LANG = "src/rco/lang/"
ENGINE = "src/rco/lang/engine.py"
ENGINE_TESTS = ("tests/lang/test_engine.py", "tests/test_lang_select.py")
NEUTRAL = ""  # the fingerprint bucket of fixtures no language package owns
# package -> other language packages whose files it imports, each with why.
# A new cross-language import makes tests/test_lang_select.py fail: an edit to
# the imported package would select the importer's tests.
KNOWN_REACH: dict[str, dict[str, str]] = {
    "c": {"proto": "rco.lang.spec runs stubs.edges, which reads generated proto stubs",
          "python": "rco.lang.spec runs stubs.edges, which reads generated Python stubs",
          "stubs": "rco.lang.spec runs stubs.edges for a file of another language"},
    "pyi": {"python": "a .pyi stub is parsed with the Python extractor"},
    "sfc": {"js": "a Vue/Svelte/Astro script block is JS", "css": "a style block is CSS"},
    "stubs": {"proto": "generated protobuf stubs", "python": "generated Python stubs"},
    "terraform": {"docker": "a Terraform docker resource builds a Dockerfile"},
}


def _is_docs(path: str) -> bool:
    low = path.casefold()
    return (low.startswith(("docs/", "doc/")) or low.endswith((".md", ".rst", ".adoc"))
            or low in {"license", "changelog.md"}) and not low.startswith("tests/")


# --- the lang tree ------------------------------------------------------------

def packages(root: Path) -> list[str]:
    base = root / LANG
    return sorted(p.name for p in base.iterdir() if (p / "__init__.py").is_file())


def test_owner(path: str, pkgs: set[str]) -> str:
    """The language package a test belongs to, or "" for a neutral test."""
    path = path.split("::", 1)[0]
    m = re.match(r"tests/lang/([^/]+)/", path) or re.fullmatch(r"tests/test_registry_(\w+)\.py", path)
    return m.group(1) if m and m.group(1) in pkgs else ""


def change_owner(path: str, pkgs: set[str]) -> str:
    """The package whose own file this is ("" when none)."""
    for rx in (r"src/rco/lang/([^/]+)/", r"tests/lang/([^/]+)/", r"tests/fixtures/select/([^/]+)/",
               r"tests/test_registry_(\w+)\.py$"):
        m = re.match(rx, path)
        if m and m.group(1) in pkgs:
            return m.group(1)
    return ""


def _module_of(path: str) -> str:
    mod = path[len("src/"):-len(".py")].replace("/", ".")
    return mod[:-len(".__init__")] if mod.endswith(".__init__") else mod


def _imports(path: str, text: str) -> list[list[str]]:
    """The rco.lang modules a file imports, each as dotted names to try in order:
    `from rco.lang.c import lex` is rco.lang.c.lex when that is a module, else rco.lang.c."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    pkg = _module_of(path).split(".")
    if not path.endswith("__init__.py"):
        pkg = pkg[:-1]
    out: list[list[str]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out += [[a.name] for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            base = pkg[:len(pkg) - (n.level - 1)] if n.level else []
            mod = ".".join([*base, *([n.module] if n.module else [])])
            out += [[f"{mod}.{a.name}", mod] for a in n.names]
    return [alts for alts in out if alts[-1].startswith("rco.lang")]


def lang_graph(root: Path) -> dict[str, set[str]]:
    """Every `src/rco/lang` .py file -> the `src/rco/lang` files it imports."""
    files = {str(p.relative_to(root)).replace(os.sep, "/") for p in (root / LANG).rglob("*.py")}
    by_mod = {_module_of(f): f for f in files}
    graph: dict[str, set[str]] = {}
    for f in sorted(files):
        deps: set[str] = set()
        for alts in _imports(f, (root / f).read_text(encoding="utf-8")):
            hit = next((by_mod[a] for a in alts if a in by_mod), None)
            if hit is None:  # a name inside a module: the longest module prefix
                parts = alts[-1].split(".")
                hit = next((by_mod[".".join(parts[:k])] for k in range(len(parts), 2, -1)
                            if ".".join(parts[:k]) in by_mod), None)
            if hit:
                deps.add(hit)
        graph[f] = deps - {f}
    return graph


def reach(graph: dict[str, set[str]], pkgs: set[str]) -> dict[str, set[str]]:
    """Package -> every `src/rco/lang` file its own files reach through imports."""
    out: dict[str, set[str]] = {}
    for p in pkgs:
        seen: set[str] = set()
        todo = [f for f in graph if change_owner(f, pkgs) == p]
        while todo:
            f = todo.pop()
            if f in seen:
                continue
            seen.add(f)
            # the engine imports every language's lex.py; a scanner edit is judged by the
            # fingerprints, so another package's rules are not reached through it
            todo += [g for g in graph.get(f, ()) if not (is_lex_file(g) and change_owner(g, pkgs) != p)]
        out[p] = seen
    return out


def cross_reach(root: Path) -> dict[str, set[str]]:
    """Package -> the other packages whose files it reaches (the real KNOWN_REACH)."""
    pkgs = set(packages(root))
    r = reach(lang_graph(root), pkgs)
    out = {}
    for p, files in r.items():
        others = {change_owner(f, pkgs) for f in files} - {p, ""}
        if others:
            out[p] = others
    return out


# --- the scanner's part of engine.py -------------------------------------------

def _units(text: str) -> dict[str, str]:
    tree = ast.parse(text)
    out: dict[str, str] = {}
    for n in tree.body:
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            continue  # the docstring
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [n.name]
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            tgts = n.targets if isinstance(n, ast.Assign) else [n.target]
            names = [t.id for t in tgts if isinstance(t, ast.Name)] or [ast.dump(n)]
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            names = [(a.asname or a.name).split(".")[0] for a in n.names]
        else:
            names = [ast.dump(n)]  # other module code: its own unit, never the scanner's
        for nm in names:
            out[nm] = out.get(nm, "") + ast.dump(n)
    return out


def _closure(text: str, start: str = "scan") -> set[str]:
    """`scan` and every top-level name it reaches, by name."""
    tree = ast.parse(text)
    uses: dict[str, set[str]] = {}
    for n in tree.body:
        names = []
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [n.name]
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            tgts = n.targets if isinstance(n, ast.Assign) else [n.target]
            names = [t.id for t in tgts if isinstance(t, ast.Name)]
        used = {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
        for nm in names:
            uses.setdefault(nm, set()).update(used)
    seen, todo = set(), [start]
    while todo:
        nm = todo.pop()
        if nm in seen or nm not in uses:
            continue
        seen.add(nm)
        todo += uses[nm]
    return seen


def engine_lexer_only(base: str | None, head: str | None) -> bool:
    """True when every changed top-level unit of engine.py is one `scan` runs."""
    if base is None or head is None:
        return False
    try:
        bu, hu = _units(base), _units(head)
        scanner = _closure(base) | _closure(head)
    except SyntaxError:
        return False
    changed = {k for k in bu.keys() | hu.keys() if bu.get(k) != hu.get(k)}
    return changed <= scanner


LEXKIT = "src/rco/lang/lexkit.py"


def is_lex_file(path: str) -> bool:
    """A language's scanner rules, or the kit they are made of: scanner code only."""
    return path == LEXKIT or re.fullmatch(r"src/rco/lang/[^/]+/lex\.py", path) is not None


# --- fingerprints ---------------------------------------------------------------

def _scan_modes(root: Path, pkg: str) -> set[str]:
    """The scan() language ids a package's files pass as a literal."""
    out = set()
    for f in sorted((root / LANG / pkg).rglob("*.py")):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "scan" \
                    and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) \
                    and isinstance(n.args[1].value, str):
                out.add(n.args[1].value)
    return out


def _strings(path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return []
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)):
            v = n.value.decode("utf-8", "replace") if isinstance(n.value, bytes) else n.value
            if len(v) > 1:
                out.append(v)
    return out


def corpus(root: Path) -> dict[str, list[list[str]]]:
    """For each bucket, sorted [mode, text] pairs: each package's fixtures and test strings in its
    scan modes; NEUTRAL: every other fixture in every mode."""
    pkgs = packages(root)
    modes = {p: _scan_modes(root, p) for p in pkgs}
    every = sorted(set().union(*modes.values()))
    fx = root / "tests" / "fixtures"
    out: dict[str, list[list[str]]] = {}
    owned_fixture_dirs = set()
    for p in pkgs:
        if not modes[p]:
            continue
        texts: set[str] = set()
        d = fx / "select" / p
        if d.is_dir():
            owned_fixture_dirs.add(d)
            texts |= {f.read_bytes().decode("utf-8-sig", "replace") for f in d.rglob("*") if f.is_file()}
        t = root / "tests" / "lang" / p
        tests = sorted(t.rglob("*.py")) if t.is_dir() else []
        reg = root / "tests" / f"test_registry_{p}.py"
        for f in [*tests, *([reg] if reg.is_file() else [])]:
            texts |= set(_strings(f))
        out[p] = sorted([m, x] for m in modes[p] for x in texts)
    neutral = set()
    for f in sorted(fx.rglob("*")):
        if f.is_file() and not any(d in f.parents for d in owned_fixture_dirs):
            neutral.add(f.read_bytes().decode("utf-8-sig", "replace"))
    out[NEUTRAL] = sorted([m, x] for m in every for x in neutral)
    return out


_FP_SCRIPT = r"""
import hashlib, json, sys
from array import array
sys.path.insert(0, sys.argv[1])
from rco.lang.engine import scan
out = {}
for bucket, items in json.load(open(sys.argv[2], encoding="utf-8")).items():
    h = hashlib.sha256()
    for mode, text in items:
        s = scan(text, mode)
        for part in (mode, text, s.nc, s.code, repr(s.comments)):
            b = part.encode("utf-8", "surrogatepass")
            h.update(len(b).to_bytes(8, "little") + b)
        h.update(array("q", s.depth).tobytes())
    out[bucket] = h.hexdigest()
json.dump(out, sys.stdout, sort_keys=True)
"""


def fingerprints(src: Path, corpus_file: Path) -> dict[str, str]:
    """For each bucket, the sha256 of the scanner's output, with the rco package under src."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["RCO_WORKERS"] = "1"
    proc = subprocess.run([sys.executable, "-c", _FP_SCRIPT, str(src), str(corpus_file)],
                          capture_output=True, text=True, env=env, check=False, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr.strip().splitlines() or ["exit %d" % proc.returncode])[-1])
    return json.loads(proc.stdout)


def _git(root: Path, *args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True).stdout


def unpack(root: Path, rev: str, dest: Path, *paths: str) -> Path:
    """paths of rev (a commit or tree) unpacked under dest; returns dest."""
    data = _git(root, "archive", "--format=tar", rev, *paths)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")
    return dest


def diff_fingerprints(head: Path, base_src_dir: Path, work: Path) -> set[str]:
    """The buckets whose scanner output differs between BASE's code and HEAD's, both run over
    HEAD's corpus. head: HEAD's tree (src/rco and tests)."""
    cfile = work / "corpus.json"
    cfile.write_text(json.dumps(corpus(head)), encoding="utf-8")
    old = fingerprints(base_src_dir, cfile)
    new = fingerprints(head / "src", cfile)
    return {b for b in old.keys() | new.keys() if old.get(b) != new.get(b)}


# --- narrowing ------------------------------------------------------------------

@dataclass
class Plan:
    narrow: bool
    keep: set[str] = field(default_factory=set)  # owner packages whose tests stay
    neutral: bool = True  # neutral tests stay
    engine: bool = False  # ENGINE_TESTS stay
    why: list[str] = field(default_factory=list)


def plan(changed: list[str], head: Path, base_text, fps) -> Plan:
    """What may stay. head: HEAD's tree; base_text(path) -> BASE's text or None;
    fps() -> the fingerprint buckets that differ (raises when it cannot compute them)."""
    pkgs = set(packages(head))
    graph: dict[str, set[str]] | None = None
    p = Plan(narrow=True, neutral=False)
    lexer = False
    for path in changed:
        if _is_docs(path):
            continue
        owner = change_owner(path, pkgs)
        if is_lex_file(path):
            lexer = True
            p.keep.add(owner)
            p.why.append(f"{path}: {owner} scanner rules")
            continue
        if path == ENGINE:
            f = head / path
            if engine_lexer_only(base_text(path), f.read_text(encoding="utf-8") if f.exists() else None):
                lexer = True
                p.why.append(f"{path}: scanner only")
                continue
        if path in ENGINE_TESTS:
            p.engine = True
            continue
        if owner and not path.startswith(LANG):
            p.keep.add(owner)
            p.neutral = True
            p.why.append(f"{path}: {owner} tests or fixtures")
            continue
        if path.startswith(LANG) and path.endswith(".py"):
            graph = graph if graph is not None else lang_graph(head)
            users = {q for q, files in reach(graph, pkgs).items() if path in files}
            if owner:
                users.add(owner)
            p.keep |= users
            p.neutral = True
            p.why.append(f"{path}: {owner or 'shared'}, reached by {', '.join(sorted(users)) or 'no package'}")
            continue
        return Plan(narrow=False, why=[f"{path}: outside the language tree, no narrowing"])
    if lexer:
        p.engine = True
        diff = fps()
        p.keep |= {b for b in diff if b != NEUTRAL}
        p.neutral = p.neutral or bool(diff)
        p.why.append("scanner output differs for: "
                     + (", ".join(sorted(b or "neutral fixtures" for b in diff)) or "no package"))
    return p


def apply(pl: Plan, tests: list[str], pkgs: set[str]) -> list[str]:
    """The tests of rco's answer the plan keeps (all of them when it does not narrow)."""
    if not pl.narrow:
        return list(tests)
    kept = []
    for t in tests:
        path = t.split("::", 1)[0]
        o = test_owner(path, pkgs)
        if path in ENGINE_TESTS:
            ok = pl.engine or pl.neutral
        elif o:
            ok = o in pl.keep
        else:
            ok = pl.neutral
        if ok:
            kept.append(t)
    return kept


def narrow(tests: list[str], changed: list[str], root: Path, base: str, head: str) -> tuple[str, list[str], str]:
    """(mode, tests, reason) for rco's test list between base and head. Mode "all" when
    the scanner fingerprint cannot be computed (fail closed)."""
    def base_text(path: str) -> str | None:
        try:
            return _git(root, "cat-file", "-p", f"{base}:{path}").decode("utf-8")
        except subprocess.CalledProcessError:
            return None

    try:
        with tempfile.TemporaryDirectory(prefix="rco-lang-") as tmp:
            t = Path(tmp)
            tree = unpack(root, head, t / "head", "src/rco", "tests")
            if not (tree / LANG).is_dir():
                return "tests", list(tests), "no src/rco/lang at HEAD, no narrowing"
            pl = plan(changed, tree, base_text,
                      lambda: diff_fingerprints(tree, unpack(root, base, t / "base", "src/rco") / "src", t))
            kept = apply(pl, tests, set(packages(tree)))
    except Exception as exc:  # noqa: BLE001 - any failure here runs everything
        return "all", [], f"language narrowing failed ({type(exc).__name__}: {exc}); running every test"
    if not pl.narrow:
        return "tests", list(tests), "; ".join(pl.why)
    reason = "language narrowing kept %d of %d: %s" % (len(kept), len(tests), "; ".join(pl.why))
    return ("tests" if kept else "none"), kept, reason


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--fingerprints", action="store_true", help="print the per-package fingerprints")
    ap.add_argument("--reach", action="store_true", help="print each package's cross-language reach")
    ap.add_argument("--report", help="an `rco tests --format json` report to narrow")
    a = ap.parse_args(argv)
    root = Path(a.repo).resolve()
    if a.reach:
        print(json.dumps({k: sorted(v) for k, v in sorted(cross_reach(root).items())}, indent=1))
        return 0
    if a.fingerprints:
        with tempfile.TemporaryDirectory() as tmp:
            cf = Path(tmp) / "c.json"
            cf.write_text(json.dumps(corpus(root)), encoding="utf-8")
            print(json.dumps(fingerprints(root / "src", cf), indent=1, sort_keys=True))
        return 0
    if a.report:
        r = json.loads(Path(a.report).read_text(encoding="utf-8"))
        mode, tests, reason = narrow(list(r.get("tests") or []), list(r.get("changed") or []),
                                     root, r["base"], r["head"])
        print(json.dumps({"mode": mode, "tests": tests, "reason": reason}, indent=1))
        return 0
    ap.error("nothing to do")
    return 2


if __name__ == "__main__":
    sys.exit(main())
