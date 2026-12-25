"""Split regression checks for rco.ci.suspect_rules (card 1646)."""
from __future__ import annotations

import ast
import importlib
from pathlib import Path

ROOT = Path(__file__).resolve()
while not (ROOT / "src" / "rco").is_dir():
    ROOT = ROOT.parent
SRC = ROOT / "src" / "rco"
PKG_DIR = SRC / "ci/suspect_rules"
SUBMODULES = ['rule', 'vetoes', 'table', 'supply_chain', 'coverage', 'path_roles']


def test_old_module_gone_and_package_present():
    assert not (SRC / "ci/suspect_rules.py").exists()
    assert (PKG_DIR / "__init__.py").is_file()
    for name in SUBMODULES:
        assert (PKG_DIR / f"{name}.py").is_file(), f"missing {name}.py"


def test_reexports_complete():
    mod = importlib.import_module("rco.ci.suspect_rules")
    assert hasattr(mod, "__all__") and len(mod.__all__) > 0
    for name in mod.__all__:
        assert hasattr(mod, name), f"missing re-export {name}"
    for name in ['Rule', 'RULES', 'POPULAR', 'COVERAGE', 'coverage_of', 'DOC_PATH', '_not_placeholder']:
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
