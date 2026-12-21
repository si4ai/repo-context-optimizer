"""maplookup: rco map --list/--search/--get and the no-rco scripts return the same node lists (card 1391)."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from rco import cli
from rco.core import fixture, maplookup
from rco.core.output import Exit

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "docs" / "guide" / "examples"

FILES = {
    "pkg/__init__.py": "",
    "pkg/a.py": "def run(x: int) -> int:\n    return x\n\n\ndef helper() -> None:\n    pass\n",
    "pkg/b.py": "def run() -> None:\n    pass\n\n\nclass Job:\n    def run(self, n: int) -> int:\n        return n\n",
    "app/main.py": "from pkg.a import run\n\n\ndef to_obj() -> dict:\n    return {}\n",
}


@pytest.fixture
def repo(tmp_path):
    root, _ = fixture.make_repo(tmp_path / "r", FILES)
    return root


def _cli(capsys, root, *args):
    code = cli.main(["map", "--repo", str(root), *args])
    return code, capsys.readouterr().out


def _map(capsys, root, *args):
    code, out = _cli(capsys, root, *args)
    assert code == Exit.OK
    return json.loads(out)


def _all(m):
    """The map's nodes in walk order, each with its file as path (card 1409)."""
    return [n for n, _ in maplookup.located(m)]


def test_get_of_a_colliding_name_returns_every_match(repo, capsys):
    m = _map(capsys, repo)
    got = _map(capsys, repo, "--get", "run")
    assert isinstance(got, list) and len(got) == 3
    assert sorted(n["kind"] for n in got) == ["function", "function", "method"]
    assert all(n in _all(m) for n in got)  # the node objects as in the map, with their file
    assert {n.get("sig") for n in got} == {"(x: int) -> int", "() -> None", "(self, n: int) -> int"}


def test_get_is_always_a_list(repo, capsys):
    assert [n["name"] for n in _map(capsys, repo, "--get", "helper")] == ["helper"]
    assert _map(capsys, repo, "--get", "no_such_name") == []


def test_list_every_node_then_by_kind_then_by_path(repo, capsys):
    m = _map(capsys, repo)
    every = _map(capsys, repo, "--list")
    assert every == _all(m) and len(every) > 5
    assert {n["kind"] for n in _map(capsys, repo, "--list", "method")} == {"method"}
    funcs = _map(capsys, repo, "--list", "function")
    assert sorted(n["name"] for n in funcs) == ["helper", "run", "run", "to_obj"]
    b = _map(capsys, repo, "--list", "pkg/b.py")
    assert sorted(n["name"] for n in b) == ["Job", "pkg.b", "run", "run"]  # children are in their file
    pkg = _map(capsys, repo, "--list", "pkg/")
    assert {n["name"] for n in pkg} >= {"helper", "Job"} and "to_obj" not in {n["name"] for n in pkg}


def test_search_matches_names_by_regex(repo, capsys):
    got = _map(capsys, repo, "--search", "^(to_|help)")
    assert sorted(n["name"] for n in got) == ["helper", "to_obj"]


def test_lookups_use_the_for_map(repo, capsys):
    m = _map(capsys, repo, "--for", "app/main.py", "--format", "json")
    got = _map(capsys, repo, "--for", "app/main.py", "--get", "run")
    assert got == [n for n in _all(m) if n["name"] == "run"]
    assert got and all(n["name"] == "run" for n in got)


def test_markdown_is_one_line_per_node(repo, capsys):
    code, out = _cli(capsys, repo, "--get", "run", "--format", "markdown")
    assert code == Exit.OK
    assert out.count("\n") == 3 and all(ln.startswith("- ") for ln in out.splitlines())


@pytest.mark.parametrize("args", [["--get", "a", "--search", "b"], ["--list", "--get", "a"],
                                  ["--search", "("]])
def test_usage_errors(repo, capsys, args):
    code, out = _cli(capsys, repo, *args)
    assert code == Exit.USAGE and out == ""


def _script_runs(argv_of, repo, capsys, tmp_path):
    full = tmp_path / "map.json"
    assert cli.main(["map", "--repo", str(repo), "--out", str(full)]) == Exit.OK
    capsys.readouterr()
    for op, flag in ((["list"], ["--list"]), (["list", "function"], ["--list", "function"]),
                     (["list", "pkg/b.py"], ["--list", "pkg/b.py"]),
                     (["search", "^(to_|help)"], ["--search", "^(to_|help)"]),
                     (["search", r"^pkg\.a$"], ["--search", r"^pkg\.a$"]),
                     (["get", "run"], ["--get", "run"]), (["get", "none"], ["--get", "none"]),
                     (["get", "pkg.a"], ["--get", "pkg.a"])):
        argv, stdin = argv_of(op, full)
        proc = subprocess.run(argv, input=stdin, capture_output=True, text=True, check=True)
        assert json.loads(proc.stdout) == _map(capsys, repo, *flag), op


def test_python_script_matches_the_flags(repo, capsys, tmp_path):
    script = EXAMPLES / "map-lookup.py"
    _script_runs(lambda op, f: ([sys.executable, str(script), *op], f.read_text()),
                 repo, capsys, tmp_path)


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")
def test_shell_script_matches_the_flags(repo, capsys, tmp_path):
    script = EXAMPLES / "map-lookup.sh"
    _script_runs(lambda op, f: (["sh", str(script), *op], f.read_text()), repo, capsys, tmp_path)


PWSH = shutil.which("pwsh") or os.environ.get("RCO_TEST_PWSH")


@pytest.mark.skipif(not PWSH, reason="pwsh not installed")
def test_powershell_script_matches_the_flags(repo, capsys, tmp_path):
    script = EXAMPLES / "map-lookup.ps1"
    def argv(op, f):
        name, *rest = op
        return [PWSH, "-NoLogo", "-NoProfile", "-File", str(script), name, *(rest or [""]), str(f)], None
    _script_runs(argv, repo, capsys, tmp_path)


def test_scripts_walk_the_for_files_parts(repo, capsys, tmp_path):
    """Card 1390: with --for, the --for file's own nodes are in parts[], and every lookup walks them."""
    full = tmp_path / "for.json"
    assert cli.main(["map", "--repo", str(repo), "--for", "pkg/a.py", "--format", "json", "--out", str(full)]) == Exit.OK
    capsys.readouterr()
    want = _map(capsys, repo, "--for", "pkg/a.py", "--get", "helper")
    assert [n["name"] for n in want] == ["helper"]
    runs = [[sys.executable, str(EXAMPLES / "map-lookup.py"), "get", "helper"]]
    if shutil.which("jq"):
        runs.append(["sh", str(EXAMPLES / "map-lookup.sh"), "get", "helper"])
    for argv in runs:
        proc = subprocess.run(argv, input=full.read_text(), capture_output=True, text=True, check=True)
        assert json.loads(proc.stdout) == want, argv[1]
    if PWSH:
        proc = subprocess.run([PWSH, "-NoLogo", "-NoProfile", "-File", str(EXAMPLES / "map-lookup.ps1"),
                               "get", "helper", str(full)], capture_output=True, text=True, check=True)
        assert json.loads(proc.stdout) == want


def test_search_and_get_match_module_and_return_line_ranges(repo, capsys):
    """Card 1392: a module name finds every node in it, with line ranges."""
    got = _map(capsys, repo, "--get", "pkg.a")
    assert got and all(n.get("module") == "pkg.a" for n in got)
    assert {n["name"] for n in got} == {"pkg.a", "run", "helper"}
    assert all(n.get("lines") and all(n["lines"]) for n in got)
    searched = _map(capsys, repo, "--search", r"^pkg\.a$")
    assert searched == got
    # name search is unchanged when the regex is not a module name
    assert sorted(n["name"] for n in _map(capsys, repo, "--search", "^(to_|help)")) == ["helper", "to_obj"]


def test_get_carries_file_and_lines(repo, capsys):
    """Card 1409: each lookup result says where to open it: its file as `path`
    (a nested node takes its nearest ancestor's) and its line range."""
    got = _map(capsys, repo, "--get", "run")
    where = sorted((n["path"], *n["lines"], n["kind"]) for n in got)
    assert where == [("pkg/a.py", 1, 2, "function"), ("pkg/b.py", 1, 2, "function"),
                     ("pkg/b.py", 6, 7, "method")]
    for n in _map(capsys, repo, "--search", "^help") + _map(capsys, repo, "--list", "method"):
        assert n["path"] and n["lines"][0]
    m = _map(capsys, repo)
    assert not any("path" in c for t in m["trees"] for n in t["nodes"]
                   for c in n.get("children") or ())   # the map itself does not grow
