"""rco.commands stays thin and rco.cli only routes (card 1372).

A command is a Spec: its name, its help line, a parser function with its own
arguments and a run. The ones with logic of their own have a file each (pack,
check, tree, update, metrics_measure); the rest sit in reports.py, one
parser function and one run each. A run has no loop, comprehension, try,
with, lambda, class or nested function (async ones count), at most MAX_IFS
branches and at most MAX_RUN_LINES lines; the work it calls lives in rco.core,
rco.measure, rco.ci or rco.init. A parser function only adds arguments (it must call add_argument, and its calls may only be `ArgumentParser`, add_argument, add_mutually_exclusive_group or _common). module-level code is under the same cap as a run: no loop, comprehension, try, with, lambda, class or branch. rco.cli
imports only the commands and the output helpers, adds no argument but
--version, emits nothing itself, and routes every Spec through ROUTES.
"""
import ast
import importlib
from pathlib import Path

import pytest

from rco import cli
from rco.commands.common import Spec

ROOT = Path(__file__).resolve().parents[1]
CMDS = ROOT / "src" / "rco" / "commands"
SHARED = ("__init__.py", "common.py")  # the package docstring, Spec and the shared helpers
MAX_IFS = 3
MAX_RUN_LINES = 20
FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
BANNED = (ast.For, ast.AsyncFor, ast.While, ast.ListComp, ast.SetComp, ast.DictComp,
          ast.GeneratorExp, ast.Try, ast.With, ast.AsyncWith, ast.Lambda, ast.ClassDef, *FUNCS)
CLI_IMPORTS = {"rco", "rco.commands", "rco.commands.common", "rco.core.output", "rco.measure"}


def _command_files() -> list[Path]:
    return sorted(p for p in CMDS.glob("*.py") if p.name not in SHARED)


def _is_args_fn(name: str) -> bool:
    return name == "_common" or name.endswith("_parser") or name == "_parser"


def _specs(path: Path) -> list[Spec]:
    mod = importlib.import_module(f"rco.commands.{path.stem}")
    return [v for v in vars(mod).values() if isinstance(v, Spec)]


_PARSER_CALLS = {"ArgumentParser", "add_argument", "add_mutually_exclusive_group", "_common"}


def _call_name(n: ast.Call) -> str:
    return getattr(n.func, "id", getattr(n.func, "attr", ""))


def _over_cap(tree: ast.Module, runs: set[str]) -> list[str]:
    """What breaks the cap in one command file; runs are the names of its Specs' runs."""
    out = []
    for n in tree.body:
        if isinstance(n, FUNCS):
            continue
        if isinstance(n, ast.ClassDef):
            out.append(f"line {n.lineno}: a class belongs in rco.commands.common")
            continue
        for m in ast.walk(n):
            if isinstance(m, (ast.If, ast.IfExp, *BANNED)):
                out.append(f"line {m.lineno}: {type(m).__name__} belongs in the algorithm")
    funcs = [n for n in tree.body if isinstance(n, FUNCS)]
    named = {f.name for f in funcs if not _is_args_fn(f.name)}
    if named != runs:
        out.append(f"functions {sorted(named ^ runs)} are not the run of exactly one Spec")
    for f in funcs:
        if _is_args_fn(f.name):
            calls = [n for n in ast.walk(f) if isinstance(n, ast.Call)]
            if not any(_call_name(c) == "add_argument" for c in calls):
                out.append(f"{f.name} line {f.lineno}: an arguments function adds no arguments")
            for n in calls:
                if _call_name(n) not in _PARSER_CALLS:
                    out.append(f"{f.name} line {n.lineno}: {_call_name(n)} in an arguments function")
            for n in ast.walk(f):
                if n is not f and isinstance(n, (ast.If, ast.IfExp, *BANNED)):
                    out.append(f"{f.name} line {n.lineno}: {type(n).__name__} in an arguments function")
            continue
        for n in ast.walk(f):
            if n is not f and isinstance(n, BANNED):
                out.append(f"{f.name} line {n.lineno}: {type(n).__name__} belongs in the algorithm")
        ifs = sum(isinstance(n, (ast.If, ast.IfExp)) for n in ast.walk(f))
        if ifs > MAX_IFS:
            out.append(f"{f.name}: {ifs} branches (cap {MAX_IFS})")
        lines = f.end_lineno - f.lineno + 1
        if lines > MAX_RUN_LINES:
            out.append(f"{f.name}: {lines} lines (cap {MAX_RUN_LINES})")
    return out


def test_every_command_file_is_within_the_logic_cap():
    bad = {}
    for p in _command_files():
        runs = {s.run.__name__ for s in _specs(p)}
        found = _over_cap(ast.parse(p.read_text(encoding="utf-8")), runs)
        if found:
            bad[p.name] = found
    assert not bad, bad


def test_every_spec_is_routed_once_under_its_own_name_and_prog():
    found = {id(s): s for p in _command_files() for s in _specs(p)}
    assert sorted(id(s) for s in cli.ROUTES.values()) == sorted(found)
    for name, spec in cli.ROUTES.items():
        assert spec.name == name and spec.help.strip()
        assert spec.parser().prog == f"rco {name}", name
        assert spec.run.__module__ == spec.parser.__module__, name


def test_every_parser_command_is_a_route_and_a_route_a_command():
    sub = next(a for a in cli.make_parser()._actions if getattr(a, "choices", None))
    top = {n for n in cli.ROUTES if " " not in n}
    assert set(sub.choices) == top | {"metrics"}
    msub = next(a for a in sub.choices["metrics"]._actions if getattr(a, "choices", None))
    assert {f"metrics {n}" for n in msub.choices} == {n for n in cli.ROUTES if n.startswith("metrics ")}


def test_the_shared_flags_are_one_helper_in_every_command_file():
    # the CLI extractor reads one file at a time, so each file keeps its own copy; none may drift
    dumps = {}
    for p in _command_files():
        for n in ast.parse(p.read_text(encoding="utf-8")).body:
            if isinstance(n, ast.FunctionDef) and n.name == "_common":
                dumps[p.name] = ast.dump(n)
    assert set(dumps) == {p.name for p in _command_files()}
    assert len(set(dumps.values())) == 1, sorted(dumps)


def test_cli_only_parses_and_routes():
    tree = ast.parse((ROOT / "src" / "rco" / "cli.py").read_text(encoding="utf-8"))
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level == 0}
    mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert {m for m in mods if m.startswith("rco")} <= CLI_IMPORTS
    calls = [getattr(n.func, "id", getattr(n.func, "attr", "")) for n in ast.walk(tree)
             if isinstance(n, ast.Call)]
    assert "emit" not in calls
    assert calls.count("add_argument") == 1, "cli.py adds --version only; arguments live in commands/"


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


@pytest.mark.parametrize("src, runs, want", [
    ("def run(args):\n    for x in args:\n        pass\n", {"run"}, "For"),
    ("def run(args):\n    return [a for a in args]\n", {"run"}, "ListComp"),
    ("async def run(args):\n    return 0\n\n\nasync def other(args):\n    return 1\n", {"run"}, "not the run"),
    ("def run(args):\n    async def inner():\n        pass\n", {"run"}, "AsyncFunctionDef"),
    ("def run(args):\n    def inner():\n        pass\n", {"run"}, "FunctionDef"),
    ("def run(args):\n    with a:\n        pass\n", {"run"}, "With"),
    ("async def run(args):\n    async with a:\n        pass\n", {"run"}, "AsyncWith"),
    ("async def run(args):\n    async for a in b:\n        pass\n", {"run"}, "AsyncFor"),
    ("def run(args):\n" + "    if a:\n        pass\n" * 4, {"run"}, "branches"),
    ("def run(args):\n" + "    x = 1\n" * 20, {"run"}, "lines"),
    ("def run(args):\n    return 0\n\n\ndef helper():\n    pass\n", {"run"}, "not the run"),
    ("class C:\n    pass\n\n\ndef run(args):\n    return 0\n", {"run"}, "class"),
    ("def _parser():\n    if a:\n        pass\n\n\ndef run(args):\n    return 0\n", {"run"}, "arguments function"),
    ("for _x in range(2):\n    pass\n\ndef run(args):\n    return 0\n", {"run"}, "For"),
    ("if True:\n    x = 1\n\ndef run(args):\n    return 0\n", {"run"}, "If"),
    ("try:\n    x = 1\nexcept Exception:\n    pass\n\ndef run(args):\n    return 0\n", {"run"}, "Try"),
    ("def _load_parser(args):\n    return args.repo\n\n\ndef run(args):\n    return 0\n", {"run"}, "adds no arguments"),
])
def test_the_cap_sees_each_way_to_grow_logic(src, runs, want):
    assert any(want in g for g in _over_cap(ast.parse(src), runs)), want


def test_the_cap_passes_a_thin_command_file():
    src = ("def _common(p):\n    p.add_argument('--repo')\n\n\n"
           "def _x_parser():\n    p = argparse.ArgumentParser()\n    p.add_argument('--x')\n    return p\n\n\n"
           "def _x(args):\n    return 0\n\n\nasync def _y(args):\n    return 0\n")
    assert _over_cap(ast.parse(src), {"_x", "_y"}) == []


def test_the_cap_sees_a_module_level_loop_in_tree():
    # D2: a top-level for in a real command file must fail, as main's cap did
    src = (CMDS / "tree.py").read_text(encoding="utf-8") + "\nfor _x in range(2):\n    pass\n"
    runs = {s.run.__name__ for s in _specs(CMDS / "tree.py")}
    assert any("For" in g for g in _over_cap(ast.parse(src), runs))
    assert _over_cap(ast.parse((CMDS / "tree.py").read_text(encoding="utf-8")), runs) == []
