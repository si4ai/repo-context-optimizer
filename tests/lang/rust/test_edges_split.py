"""Split regression checks for rco.lang.rust.edges (card 1646)."""
from __future__ import annotations

import ast
import importlib
from pathlib import Path

ROOT = Path(__file__).resolve()
while not (ROOT / "src" / "rco").is_dir():
    ROOT = ROOT.parent
SRC = ROOT / "src" / "rco"
PKG_DIR = SRC / "lang/rust/edges"
SUBMODULES = ['syntax', 'use_tree', 'cargo', 'mod_summary', 'resolve', 'index']


def test_old_module_gone_and_package_present():
    assert not (SRC / "lang/rust/edges.py").exists()
    assert (PKG_DIR / "__init__.py").is_file()
    for name in SUBMODULES:
        assert (PKG_DIR / f"{name}.py").is_file(), f"missing {name}.py"


def test_reexports_complete():
    mod = importlib.import_module("rco.lang.rust.edges")
    assert hasattr(mod, "__all__") and len(mod.__all__) > 0
    for name in mod.__all__:
        assert hasattr(mod, name), f"missing re-export {name}"
    for name in ['_rs', '_rs_externals', 'index', '_CargoReader', '_RustSummaryReader', '_walk']:
        assert hasattr(mod, name), f"missing expected symbol {name}"


def test_sibling_imports_acyclic():
    graph: dict[str, set[str]] = {name: set() for name in SUBMODULES}
    for name in SUBMODULES:
        tree = ast.parse((PKG_DIR / f"{name}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module in graph:
                graph[name].add(node.module)

    visiting: set[str] = set()
    visited: set[str] = set()

    def dfs(u: str) -> None:
        visiting.add(u)
        for v in graph[u]:
            assert v not in visiting, f"cyclic sibling import: {u} -> {v}"
            if v not in visited:
                dfs(v)
        visiting.remove(u)
        visited.add(u)

    for name in SUBMODULES:
        if name not in visited:
            dfs(name)


def test_cache_keys_pinned_to_old_module_name():
    cargo_txt = (PKG_DIR / "cargo.py").read_text(encoding="utf-8")
    mod_txt = (PKG_DIR / "mod_summary.py").read_text(encoding="utf-8")
    assert '"rco.lang.rust.edges"' in cargo_txt
    assert '"rco.lang.rust.edges"' in mod_txt
