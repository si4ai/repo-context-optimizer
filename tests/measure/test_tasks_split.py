"""Split regression checks for rco.measure.tasks (card 1646)."""
from __future__ import annotations

import ast
from pathlib import Path

import rco.measure.tasks as mod

PKG_DIR = Path(mod.__file__).resolve().parent
SUBMODULES = ['inputs', 'subjects', 'commit_tasks', 'merge_tasks', 'report']


def test_old_module_gone_and_package_present():
    assert not PKG_DIR.with_suffix(".py").exists()
    assert (PKG_DIR / "__init__.py").is_file()
    for name in SUBMODULES:
        assert (PKG_DIR / f"{name}.py").is_file(), f"missing {name}.py"


def test_reexports_complete():
    assert hasattr(mod, "__all__") and len(mod.__all__) > 0
    for name in mod.__all__:
        assert hasattr(mod, name), f"missing re-export {name}"
    for name in ['SCHEMA', 'Tag', '_tags', 'Subject', 'TasksReport', 'tasks', 'from_args', '_t1', '_t3']:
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


def test_monkeypatch_tags_reaches_commit_tasks(monkeypatch):
    seen = []
    def fake_tags(repo, rev, paths):
        seen.append((repo, rev, tuple(paths)))
        return "", []
    monkeypatch.setattr(mod, "_tags", fake_tags)
    mod._defs(Path("."), "HEAD", ["a.py"])
    assert len(seen) == 1
