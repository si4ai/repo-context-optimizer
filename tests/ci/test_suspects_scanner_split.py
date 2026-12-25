"""Split regression checks for rco.ci.suspects.scanner (card 1646)."""
from __future__ import annotations

import ast
import importlib
from pathlib import Path

ROOT = Path(__file__).resolve()
while not (ROOT / "src" / "rco").is_dir():
    ROOT = ROOT.parent
SRC = ROOT / "src" / "rco"
PKG_DIR = SRC / "ci/suspects/scanner"
SUBMODULES = ['literals', 'line_scan', 'combos', 'layer_checks', 'archive_names']


def test_old_module_gone_and_package_present():
    assert not (SRC / "ci/suspects/scanner.py").exists()
    assert (PKG_DIR / "__init__.py").is_file()
    for name in SUBMODULES:
        assert (PKG_DIR / f"{name}.py").is_file(), f"missing {name}.py"


def test_reexports_complete():
    mod = importlib.import_module("rco.ci.suspects.scanner")
    assert hasattr(mod, "__all__") and len(mod.__all__) > 0
    for name in mod.__all__:
        assert hasattr(mod, name), f"missing re-export {name}"
    for name in ['literals', 'scan_text', 'combos', 'structure_hits', 'text_hits', 'archive_name_hits', '_scan_text_with_caps']:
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
