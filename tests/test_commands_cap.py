"""rco.commands stays thin and rco.cli only parses and routes (card 1372).

Each src/rco/commands/<command>.py holds one `run(args)` with no loop,
comprehension, try, with, lambda or class, at most MAX_IFS branches and at
most MAX_RUN_LINES lines; the logic it calls lives in rco.core, rco.measure,
rco.ci or rco.init. rco.cli imports only the commands, the output helpers
and the budget default for its help text, emits nothing itself, and routes
every command through its tables.
"""
import ast
from pathlib import Path

from rco import cli

ROOT = Path(__file__).resolve().parents[1]
CMDS = ROOT / "src" / "rco" / "commands"
SHARED = ("__init__.py", "common.py")  # the package docstring and the shared helpers
MAX_IFS = 3
MAX_RUN_LINES = 20
BANNED = (ast.For, ast.AsyncFor, ast.While, ast.ListComp, ast.SetComp, ast.DictComp,
          ast.GeneratorExp, ast.Try, ast.With, ast.Lambda, ast.ClassDef)
CLI_IMPORTS = {"rco", "rco.commands", "rco.commands.check", "rco.commands.diff", "rco.commands.init",
               "rco.commands.common", "rco.core.output", "rco.core.forest_model", "rco.measure"}


def _command_files() -> list[Path]:
    return sorted(p for p in CMDS.glob("*.py") if p.name not in SHARED)


def _over_cap(tree: ast.Module) -> list[str]:
    out = []
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if [f.name for f in funcs] != ["run"]:
        out.append("one function, run(args)")
    for n in ast.walk(tree):
        if isinstance(n, BANNED):
            out.append(f"line {n.lineno}: {type(n).__name__} belongs in the algorithm, not the command")
    ifs = sum(isinstance(n, (ast.If, ast.IfExp)) for n in ast.walk(tree))
    if ifs > MAX_IFS:
        out.append(f"{ifs} branches (cap {MAX_IFS})")
    for f in funcs:
        lines = f.end_lineno - f.lineno + 1
        if lines > MAX_RUN_LINES:
            out.append(f"run is {lines} lines (cap {MAX_RUN_LINES})")
    return out


def test_every_command_file_is_within_the_logic_cap():
    found = {p.name: _over_cap(ast.parse(p.read_text(encoding="utf-8"))) for p in _command_files()}
    bad = {k: v for k, v in found.items() if v}
    assert not bad, bad


def test_every_command_file_is_routed_and_every_route_has_its_file():
    routed = {f"{n}.py" for n in cli.COMMANDS} | {f"metrics_{n}.py" for n in cli.METRICS}
    assert routed == {p.name for p in _command_files()}
    for table, prefix in ((cli.COMMANDS, ""), (cli.METRICS, "metrics_")):
        for name, fn in table.items():
            assert fn.__module__ == f"rco.commands.{prefix}{name}", (name, fn.__module__)


def test_every_parser_command_has_a_route():
    sub = next(a for a in cli.make_parser()._actions if getattr(a, "choices", None))
    names = set(sub.choices)
    assert names == set(cli.COMMANDS) | {"metrics"}
    msub = next(a for a in sub.choices["metrics"]._actions if getattr(a, "choices", None))
    assert set(msub.choices) == set(cli.METRICS)


def test_cli_only_parses_and_routes():
    tree = ast.parse((ROOT / "src" / "rco" / "cli.py").read_text(encoding="utf-8"))
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level == 0}
    mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert {m for m in mods if m.startswith("rco")} <= CLI_IMPORTS
    calls = {getattr(n.func, "id", getattr(n.func, "attr", "")) for n in ast.walk(tree)
             if isinstance(n, ast.Call)}
    assert "emit" not in calls


def test_the_cap_sees_a_loop_a_second_function_and_too_many_branches():
    src = ("def run(args):\n    for x in args:\n        pass\n"
           "    if a:\n        pass\n    if b:\n        pass\n    if c:\n        pass\n"
           "    if d:\n        pass\n\n\ndef helper():\n    pass\n")
    got = _over_cap(ast.parse(src))
    assert any("one function" in g for g in got)
    assert any("For" in g for g in got)
    assert any("branches" in g for g in got)
    assert _over_cap(ast.parse("def run(args):\n    return 0\n")) == []
