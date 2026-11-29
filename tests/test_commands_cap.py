"""rco.commands stays thin and rco.cli only routes (cards 1372, 1379).

A command is a Command or ReportCommand subclass (rco.commands.common) plus a
Spec. The ones with logic of their own have a file each (pack, check, tree,
update, metrics_measure); the rest sit in reports.py. A run (or a
ReportCommand.report) has no loop, comprehension, try, with, lambda, class
or nested function (async ones count), at most MAX_IFS branches and at most
MAX_RUN_LINES lines; the work it calls lives in rco.core, rco.measure, rco.ci
or rco.init. add_arguments only adds arguments (its calls may only be
ArgumentParser, add_argument or add_mutually_exclusive_group). module-level
code is under the same cap as a run, except Command/ReportCommand subclasses
and their Spec assignment. rco.cli imports only the commands and the output
helpers, adds no argument but --version, emits nothing itself, and routes
every Spec through ROUTES.
"""
import ast
import importlib
from pathlib import Path

import pytest

from rco import cli
from rco.commands.common import Spec

ROOT = Path(__file__).resolve().parents[1]
CMDS = ROOT / "src" / "rco" / "commands"
SHARED = ("__init__.py", "common.py")  # the package docstring, Command, ReportCommand, Spec
MAX_IFS = 3
MAX_RUN_LINES = 20
FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
BANNED = (ast.For, ast.AsyncFor, ast.While, ast.ListComp, ast.SetComp, ast.DictComp,
          ast.GeneratorExp, ast.Try, ast.With, ast.AsyncWith, ast.Lambda, ast.ClassDef, *FUNCS)
CLI_IMPORTS = {"rco", "rco.commands", "rco.commands.common", "rco.core.output", "rco.measure"}
_COMMAND_BASES = {"Command", "ReportCommand"}
_ARGS_METHODS = {"add_arguments", "add_shared"}
_RUN_METHODS = {"run", "report"}


def _command_files() -> list[Path]:
    return sorted(p for p in CMDS.glob("*.py") if p.name not in SHARED)


def _is_command_class(n: ast.ClassDef) -> bool:
    return any(getattr(b, "id", getattr(b, "attr", "")) in _COMMAND_BASES for b in n.bases)


def _specs(path: Path) -> list[Spec]:
    mod = importlib.import_module(f"rco.commands.{path.stem}")
    return [v for v in vars(mod).values() if isinstance(v, Spec)]


_PARSER_CALLS = {"ArgumentParser", "add_argument", "add_mutually_exclusive_group"}


def _call_name(n: ast.Call) -> str:
    return getattr(n.func, "id", getattr(n.func, "attr", ""))


def _walk_cap(fn: ast.AST, label: str, out: list[str], *, args: bool = False, run: bool = False) -> None:
    banned = (ast.If, ast.IfExp, *BANNED) if args else BANNED
    for n in ast.walk(fn):
        if n is fn:
            continue
        if isinstance(n, banned):
            out.append(f"{label} line {n.lineno}: {type(n).__name__} belongs in the algorithm"
                       if not args else f"{label} line {n.lineno}: {type(n).__name__} in an arguments function")
    if args:
        calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
        if not any(_call_name(c) == "add_argument" for c in calls):
            out.append(f"{label} line {fn.lineno}: an arguments function adds no arguments")
        for n in calls:
            if _call_name(n) not in _PARSER_CALLS:
                out.append(f"{label} line {n.lineno}: {_call_name(n)} in an arguments function")
        return
    if run:
        ifs = sum(isinstance(n, (ast.If, ast.IfExp)) for n in ast.walk(fn))
        if ifs > MAX_IFS:
            out.append(f"{label}: {ifs} branches (cap {MAX_IFS})")
        lines = fn.end_lineno - fn.lineno + 1
        if lines > MAX_RUN_LINES:
            out.append(f"{label}: {lines} lines (cap {MAX_RUN_LINES})")


def _over_cap(tree: ast.Module, n_specs: int) -> list[str]:
    """What breaks the cap in one command file; n_specs is how many Specs it exports."""
    out = []
    classes = []
    for n in tree.body:
        if isinstance(n, FUNCS):
            out.append(f"line {n.lineno}: a module-level function belongs on the Command")
            continue
        if isinstance(n, ast.ClassDef):
            if not _is_command_class(n):
                out.append(f"line {n.lineno}: a class belongs in rco.commands.common")
            else:
                classes.append(n)
            continue
        for m in ast.walk(n):
            if isinstance(m, (ast.If, ast.IfExp, *BANNED)):
                out.append(f"line {m.lineno}: {type(m).__name__} belongs in the algorithm")
    if len(classes) != n_specs:
        out.append(f"{len(classes)} Command subclasses for {n_specs} Specs")
    for cls in classes:
        methods = {n.name: n for n in cls.body if isinstance(n, FUNCS)}
        if "add_arguments" not in methods:
            out.append(f"{cls.name}: missing add_arguments")
        for name, fn in methods.items():
            if name in _ARGS_METHODS:
                _walk_cap(fn, f"{cls.name}.{name}", out, args=True)
            elif name in _RUN_METHODS:
                _walk_cap(fn, f"{cls.name}.{name}", out, run=True)
            else:
                out.append(f"{cls.name}.{name} line {fn.lineno}: extra method")
    return out


def test_every_command_file_is_within_the_logic_cap():
    bad = {}
    for p in _command_files():
        found = _over_cap(ast.parse(p.read_text(encoding="utf-8")), len(_specs(p)))
        if found:
            bad[p.name] = found
    assert not bad, bad


def test_every_spec_is_routed_once_under_its_own_name_and_prog():
    found = {id(s): s for p in _command_files() for s in _specs(p)}
    assert sorted(id(s) for s in cli.ROUTES.values()) == sorted(found)
    for name, spec in cli.ROUTES.items():
        assert spec.name == name and spec.help.strip()
        assert spec.parser().prog == f"rco {name}", name
        # parser lives on Command in common; run is the subclass or ReportCommand.run
        assert spec.run.__module__.startswith("rco.commands"), name
        assert spec.parser.__module__.startswith("rco.commands"), name


def test_every_parser_command_is_a_route_and_a_route_a_command():
    sub = next(a for a in cli.make_parser()._actions if getattr(a, "choices", None))
    top = {n for n in cli.ROUTES if " " not in n}
    assert set(sub.choices) == top | {"metrics"}
    msub = next(a for a in sub.choices["metrics"]._actions if getattr(a, "choices", None))
    assert {f"metrics {n}" for n in msub.choices} == {n for n in cli.ROUTES if n.startswith("metrics ")}


def test_the_shared_flags_parse_the_same_in_every_command():
    for name in cli.ROUTES:
        if name == "metrics check":
            continue
        ns = cli.make_parser().parse_args([*name.split(), *_required(name), "--format", "json"])
        assert ns.format == "json" and ns.repo == "." and ns.out is None, name


def _required(name: str) -> list[str]:
    return {"check": [], "plan": ["a", "b"], "triage": ["a"], "notice": ["a"], "pin": ["--for", "x"],
            "drift": ["p"], "metrics summary": ["p"],
            "metrics measure": ["--base", "a", "--head", "b", "--pr", "1"]}.get(name, [])


def test_cli_only_parses_and_routes():
    tree = ast.parse((ROOT / "src" / "rco" / "cli.py").read_text(encoding="utf-8"))
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level == 0}
    mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert {m for m in mods if m.startswith("rco")} <= CLI_IMPORTS
    calls = [getattr(n.func, "id", getattr(n.func, "attr", "")) for n in ast.walk(tree)
             if isinstance(n, ast.Call)]
    assert "emit" not in calls
    assert calls.count("add_argument") == 1, "cli.py adds --version only; arguments live in commands/"


def _src_tree(src: str) -> ast.Module:
    return ast.parse(src)


@pytest.mark.parametrize("src, n_specs, want", [
    ("class C(Command):\n    def add_arguments(self, p):\n        p.add_argument('--x')\n"
     "    def run(self, args):\n        for x in args:\n            pass\n", 1, "For"),
    ("class C(Command):\n    def add_arguments(self, p):\n        p.add_argument('--x')\n"
     "    def run(self, args):\n        return [a for a in args]\n", 1, "ListComp"),
    ("class C(Command):\n    def add_arguments(self, p):\n        p.add_argument('--x')\n"
     "    def run(self, args):\n        def inner():\n            pass\n", 1, "FunctionDef"),
    ("class C(Command):\n    def add_arguments(self, p):\n        p.add_argument('--x')\n"
     "    def run(self, args):\n        with a:\n            pass\n", 1, "With"),
    ("class C(Command):\n    def add_arguments(self, p):\n        p.add_argument('--x')\n"
     "    def run(self, args):\n" + "        if a:\n            pass\n" * 4, 1, "branches"),
    ("class C(Command):\n    def add_arguments(self, p):\n        p.add_argument('--x')\n"
     "    def run(self, args):\n" + "        x = 1\n" * 20, 1, "lines"),
    ("class C:\n    pass\n", 0, "class belongs"),
    ("class C(Command):\n    def add_arguments(self, p):\n        if a:\n            pass\n"
     "    def run(self, args):\n        return 0\n", 1, "arguments function"),
    ("for _x in range(2):\n    pass\nclass C(Command):\n"
     "    def add_arguments(self, p):\n        p.add_argument('--x')\n"
     "    def run(self, args):\n        return 0\n", 1, "For"),
    ("def helper():\n    return 0\n", 0, "module-level function"),
    ("class C(Command):\n    def run(self, args):\n        return 0\n", 1, "missing add_arguments"),
    ("class C(Command):\n    def add_arguments(self, p):\n        p.add_argument('--x')\n"
     "    def helper(self, args):\n        return 0\n    def run(self, args):\n        return 0\n",
     1, "extra method"),
])
def test_the_cap_sees_each_way_to_grow_logic(src, n_specs, want):
    assert any(want in g for g in _over_cap(ast.parse(src), n_specs)), want


def test_the_cap_passes_a_thin_command_file():
    src = ("class X(Command):\n"
           "    def add_arguments(self, p):\n"
           "        p = argparse.ArgumentParser()\n"
           "        p.add_argument('--x')\n"
           "    def run(self, args):\n"
           "        return 0\n\n"
           "class Y(ReportCommand):\n"
           "    def add_arguments(self, p):\n"
           "        p.add_argument('--y')\n"
           "    def report(self, args):\n"
           "        return 0\n")
    assert _over_cap(ast.parse(src), 2) == []


def test_the_cap_sees_a_module_level_loop_in_tree():
    src = (CMDS / "tree.py").read_text(encoding="utf-8") + "\nfor _x in range(2):\n    pass\n"
    n = len(_specs(CMDS / "tree.py"))
    assert any("For" in g for g in _over_cap(ast.parse(src), n))
    assert _over_cap(ast.parse((CMDS / "tree.py").read_text(encoding="utf-8")), n) == []
