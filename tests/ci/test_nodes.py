"""rco tests at function level: node IDs a change reaches, and when a file runs whole (card 1410)."""
import json
import subprocess
import sys

from rco import cli
from rco.ci.affected import affected
from rco.ci.nodes import Scan, change, parse, select_nodes, taint, tree_scans
from rco.core import fixture
from rco.core.output import Exit

LIB = b"""import os

LIMIT = 3


def add(a, b):
    return a + b


def mul(a, b):
    return a * b


class Box:
    size = 1

    def grow(self):
        return self.size + LIMIT

    def shrink(self):
        return self.size - 1
"""

TESTS = b"""from lib import Box, add, mul


def test_add():
    assert add(1, 2) == 3


def test_mul():
    assert mul(2, 3) == 6


class TestBox:
    def test_grow(self):
        assert Box().grow() == 4

    def test_shrink(self):
        assert Box().shrink() == 0


def helper():
    return add(0, 0)


def test_via_helper():
    assert helper() == 0
"""


INDIRECT = b"""
import pytest


@pytest.mark.parametrize("x", [1], indirect=True)
def test_i(x):
    pass
"""

CONFTEST = b"""import pytest
from lib import mul


@pytest.fixture
def m():
    return mul(1, 1)
"""


USES_M = b"""

def test_m(m):
    assert m == 1
"""

RUNS_SCRIPT = b"""
import subprocess

subprocess.run(["sh", "ci/run.sh"])
"""

RUNS_IN_TEST = b"""

def test_script():
    import subprocess
    subprocess.run(["sh", "ci/run.sh"])
"""


def _pick(base_lib, head_lib, tests=TESTS, extra=None, changed=("lib.py",), cautious=False):
    head = {"lib.py": head_lib, "tests/test_lib.py": tests, **(extra or {})}
    base = {"lib.py": base_lib, "tests/test_lib.py": tests, **(extra or {})}
    rev = {"lib.py": {"tests/test_lib.py"}}
    return select_nodes(list(changed), ["tests/test_lib.py"], ["lib.py", "tests/test_lib.py", *(extra or {})],
                        base, head, rev, cautious=cautious)


def test_change_cuts_units_and_ignores_moves_and_comments():
    moved = LIB.replace(b"def add(a, b):\n    return a + b\n\n\n", b"") + \
        b"\n\n# a comment\ndef add(a, b):\n    return a + b\n"
    assert change(LIB, moved).names == frozenset()
    c = change(LIB, LIB.replace(b"a * b", b"b * a"))
    assert c.names == {"mul"} and not c.opaque and not c.fixtures
    assert change(LIB, LIB.replace(b"LIMIT = 3", b"LIMIT = 4")).names == {"LIMIT"}
    assert change(LIB, LIB + b"\nprint('x')\n").opaque  # module-level code with no name
    assert change(LIB, b"def (").opaque  # does not parse
    assert change(None, b"def new():\n    pass\n").names == {"new"}  # an added file
    assert change(LIB, LIB + b"\nif __name__ == '__main__':\n    add(1, 2)\n").names == frozenset()


def test_a_changed_function_selects_only_the_tests_that_reach_it():
    n = _pick(LIB, LIB.replace(b"a * b", b"b * a"))
    assert n.nodes == ("tests/test_lib.py::test_mul",) and n.whole == ()
    n = _pick(LIB, LIB.replace(b"a + b", b"b + a"))
    assert n.nodes == ("tests/test_lib.py::test_add", "tests/test_lib.py::test_via_helper")


def test_a_method_selects_its_callers_and_a_constant_its_readers():
    n = _pick(LIB, LIB.replace(b"self.size - 1", b"self.size - 2"))
    # only a test that calls shrink can see it; building a Box does not run it
    assert n.nodes == ("tests/test_lib.py::TestBox::test_shrink",)
    # a dunder runs where the caller names only the class: every test that builds a Box
    init = LIB.replace(b"    size = 1\n", b"    size = 1\n\n    def __init__(self):\n        self.size = 1\n")
    n = _pick(init, init.replace(b"self.size = 1", b"self.size = 2"))
    assert n.nodes == ("tests/test_lib.py::TestBox::test_grow", "tests/test_lib.py::TestBox::test_shrink")
    n = _pick(LIB, LIB.replace(b"LIMIT = 3", b"LIMIT = 4"))
    assert "tests/test_lib.py::TestBox::test_grow" in n.nodes
    assert "tests/test_lib.py::test_add" not in n.nodes


def test_a_changed_test_selects_itself():
    t2 = TESTS.replace(b"mul(2, 3) == 6", b"mul(3, 2) == 6")
    head = {"lib.py": LIB, "tests/test_lib.py": t2}
    base = {"lib.py": LIB, "tests/test_lib.py": TESTS}
    n = select_nodes(["tests/test_lib.py"], ["tests/test_lib.py"], ["tests/test_lib.py"], base, head, {})
    assert n.nodes == ("tests/test_lib.py::test_mul",)


def test_a_test_class_body_change_selects_the_class_and_a_pytestmark_the_file():
    # card 1421: select_nodes maps both, so the _cover_tests net does not fire
    cls = b"from lib import add\n\n\nclass TestK:\n    K = 1\n\n    def test_k(self):\n        assert add(self.K, 0)\n\n\ndef test_free():\n    pass\n"
    head = {"lib.py": LIB, "tests/test_lib.py": cls.replace(b"K = 1", b"K = 0")}
    n = select_nodes(["tests/test_lib.py"], ["tests/test_lib.py"], ["tests/test_lib.py"],
                     {"lib.py": LIB, "tests/test_lib.py": cls}, head, {})
    assert n.nodes == ("tests/test_lib.py::TestK",) and n.whole == ()
    assert dict(n.why) == {"tests/test_lib.py::TestK": "its class body changed"}
    marked = b"import pytest\n\npytestmark = pytest.mark.slow\n" + cls
    n = select_nodes(["tests/test_lib.py"], ["tests/test_lib.py"], ["tests/test_lib.py"],
                     {"lib.py": LIB, "tests/test_lib.py": marked},
                     {"lib.py": LIB, "tests/test_lib.py": marked.replace(b"slow", b"fast")}, {})
    assert n.whole == (("tests/test_lib.py", "its module-level pytestmark changed, which marks every test in it"),)
    # a changed test method still selects only that method
    n = select_nodes(["tests/test_lib.py"], ["tests/test_lib.py"], ["tests/test_lib.py"],
                     {"lib.py": LIB, "tests/test_lib.py": cls},
                     {"lib.py": LIB, "tests/test_lib.py": cls.replace(b"add(self.K, 0)", b"add(0, self.K)")}, {})
    assert n.nodes == ("tests/test_lib.py::TestK::test_k",)


def test_whole_file_fallbacks():
    opaque = _pick(LIB, LIB + b"\nprint('x')\n")
    assert opaque.nodes == ("tests/test_lib.py",)
    assert opaque.whole == (("tests/test_lib.py", "reaches a change the name match cannot see"),)
    # unsure what a file imports or feeds a fixture: --cautious runs it whole, the
    # direct set picks the tests that name the change
    dyn = _pick(LIB, LIB.replace(b"a * b", b"b * a"), TESTS + b"\nimport importlib\n", cautious=True)
    assert dyn.whole == (("tests/test_lib.py", "imports by a computed name"),)
    dyn = _pick(LIB, LIB.replace(b"a * b", b"b * a"), TESTS + b"\nimport importlib\n")
    assert dyn.whole == () and dyn.nodes == ("tests/test_lib.py::test_mul",)
    ind = _pick(LIB, LIB.replace(b"a * b", b"b * a"),
                TESTS + INDIRECT, cautious=True)
    assert ind.whole == (("tests/test_lib.py", "parametrize indirect="),)
    conf = CONFTEST
    # a plain fixture is matched by the argument that asks for it
    fx = _pick(LIB, LIB.replace(b"a * b", b"b * a"), TESTS + USES_M, extra={"tests/conftest.py": conf})
    assert fx.nodes == ("tests/test_lib.py::test_m", "tests/test_lib.py::test_mul") and fx.whole == ()
    # an autouse fixture runs for every test under it
    auto = conf.replace(b"@pytest.fixture", b"@pytest.fixture(autouse=True)")
    fx = _pick(LIB, LIB.replace(b"a * b", b"b * a"), extra={"tests/conftest.py": auto})
    assert fx.whole == (("tests/test_lib.py",
                         "autouse fixture, hook or pytestmark in tests/conftest.py reaches a change"),)
    # a changed conftest.py with module-level code runs every test under it whole
    n = select_nodes(["tests/conftest.py"], ["tests/test_lib.py"], ["tests/conftest.py"],
                     {"tests/conftest.py": conf, "tests/test_lib.py": TESTS},
                     {"tests/conftest.py": conf + b"\nsys.path.insert(0, 'x')\n", "tests/test_lib.py": TESTS},
                     {})
    assert n.whole == (("tests/test_lib.py", "a conftest.py over it changed in module-level code"),)
    # a non-Python change the test runs by path from module-level code
    head = {"lib.py": LIB, "tests/test_lib.py": TESTS + RUNS_SCRIPT}
    n = select_nodes(["ci/run.sh"], ["tests/test_lib.py"], ["ci/run.sh", "tests/test_lib.py"],
                     head, head, {}, {"ci/run.sh": ("tests/test_lib.py",)})
    assert n.whole == (("tests/test_lib.py", "reaches a change the name match cannot see"),)
    # the same script run inside one test selects that test
    head = {"lib.py": LIB, "tests/test_lib.py": TESTS + RUNS_IN_TEST}
    n = select_nodes(["ci/run.sh"], ["tests/test_lib.py"], ["ci/run.sh", "tests/test_lib.py"],
                     head, head, {}, {"ci/run.sh": ("tests/test_lib.py",)})
    assert n.nodes == ("tests/test_lib.py::test_script",) and n.whole == ()


def test_taint_reaches_through_helpers_aliases_and_strings():
    mods = [parse(b"from lib import add as plus\n\ndef h():\n    return plus(1, 1)\n"),
            parse(b"def t(monkeypatch):\n    monkeypatch.setattr(m, 'h', None)\n")]
    assert {"plus", "h", "t"} <= taint({"add"}, mods)


REPO = {
    "pyproject.toml": "[tool.pytest.ini_options]\npythonpath = ['.']\n",
    "lib.py": LIB.decode(),
    "tests/test_lib.py": TESTS.decode(),
    "README.md": "x\n",
}


def test_cli_lists_node_ids_pytest_runs_and_a_planted_bug_is_caught(tmp_path, capsys):
    """Self-test: the subset rco picks fails on a bug planted in the changed function."""
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"lib.py": LIB.replace(b"a * b", b"a * b * 1").decode()})
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--list"]) == Exit.OK
    nodes = capsys.readouterr().out.split()
    assert nodes == ["tests/test_lib.py::test_mul"]
    args = tmp_path / "nodes.txt"
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--list", "--out", str(args)]) == Exit.OK
    assert args.read_text().split() == nodes  # `pytest @nodes.txt`

    def run(*a):
        return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *a],
                              cwd=repo, capture_output=True, text=True)
    ok = run(*nodes)
    assert ok.returncode == 0 and "1 passed" in ok.stdout, ok.stdout
    (repo / "lib.py").write_text(LIB.replace(b"a * b", b"a + b").decode())  # the planted bug
    bad = run(*nodes)
    assert bad.returncode == 1 and "1 failed" in bad.stdout, bad.stdout
    full = run()
    failed = {ln.split()[1] for ln in full.stdout.splitlines() if ln.startswith("FAILED")}
    assert failed == {"tests/test_lib.py::test_mul"}  # the full suite fails nowhere else


def test_docs_select_nothing_and_config_runs_everything_whole(tmp_path, capsys):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"README.md": "y\n"})
    r = affected(repo, s1, s2)
    assert r.select == "none" and r.nodes == ()
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--list"]) == Exit.OK
    assert capsys.readouterr().out == "\n"
    s3 = fixture.commit(repo, {"pyproject.toml": "[tool.pytest.ini_options]\naddopts = '-x'\n"})
    assert cli.main(["tests", "--repo", str(repo), s2, s3, "--json"]) == Exit.OK  # card 1682: compact Markdown default
    obj = json.loads(capsys.readouterr().out)
    assert obj["select"] == "all" and obj["nodes"] == ["tests/test_lib.py"] and obj["whole"] == {}


def test_a_file_read_by_path_selects_the_tests_that_reach_its_reader_units():
    """card 1410: a word list read by one helper runs the tests of that helper only;
    a reader that names it outside any unit, or a non-Python reader, runs whole."""
    tool = b"""from pathlib import Path

WORDS = Path(__file__).parent / "words.txt"


def allowed(w):
    return w in WORDS.read_text().split()


def other(w):
    return w.upper()
"""
    tests = b"""from tools.check import allowed, other


def test_allowed():
    assert allowed("x")


def test_other():
    assert other("x") == "X"
"""
    head = {"tools/check.py": tool, "tests/test_check.py": tests}
    rev = {"tools/check.py": {"tests/test_check.py"}}
    files = ["tools/check.py", "tests/test_check.py"]
    n = select_nodes(["tools/words.txt"], ["tests/test_check.py"], files, head, head, rev,
                     {"tools/words.txt": ("tools/check.py",)})
    assert n.nodes == ("tests/test_check.py::test_allowed",) and n.whole == ()
    bare = {**head, "tools/check.py": tool + b"\nprint('words.txt')\n"}
    n = select_nodes(["tools/words.txt"], ["tests/test_check.py"], files, bare, bare, rev,
                     {"tools/words.txt": ("tools/check.py",)})
    assert n.whole == (("tests/test_check.py", "reaches a change the name match cannot see"),)


def test_an_outside_import_changes_only_its_users_in_that_file():
    """card 1410: a new `import pytest` or `from pathlib import Path` is not a change to
    every unit in the repo that says pytest or Path; an in-repo import may be re-exported."""
    base = b"import json\n\n\ndef a():\n    return 1\n\n\ndef b():\n    return 2\n"
    head = b"import json\nfrom pathlib import Path\n\n\ndef a():\n    return 1\n\n\ndef b():\n    return Path\n"
    assert change(base, head, frozenset({"pkg"})).names == {"b"}
    assert change(base, head).names == {"Path", "b"}  # no roots: every import is in-repo
    reexport = base.replace(b"import json", b"from pkg.impl import f")
    assert change(base, reexport, frozenset({"pkg"})).names == {"f"}  # json had no users


def test_a_new_test_file_taints_only_itself():
    new = b"""from pathlib import Path

ROOT = Path(__file__).parent


def test_root():
    assert ROOT


def test_plain():
    assert 1
"""
    other = b"""ROOT = 1


def test_other():
    assert ROOT
"""
    head = {"tests/test_new.py": new, "tests/test_other.py": other}
    n = select_nodes(["tests/test_new.py"], ["tests/test_new.py", "tests/test_other.py"],
                     ["tests/test_new.py"], {"tests/test_other.py": other}, head, {})
    assert n.nodes == ("tests/test_new.py::test_plain", "tests/test_new.py::test_root")


def test_tree_scans_read_repo_paths_off_the_ast():
    """card 1410: the directories a file walks, from __file__, Path() and os.path,
    through module-level and local names; a path from a parameter is not the repo's."""
    text = b"""import glob
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "pkg"
PKGS = [p for p in (SRC / "lang").iterdir()]


def test_walk():
    here = os.path.dirname(os.path.abspath(__file__))
    for _ in os.walk(os.path.join(here, "data")):
        pass


def test_glob():
    assert glob.glob("docs/**/*.md")


def test_tmp(tmp_path):
    assert not list(tmp_path.rglob("*.py"))
    root = tmp_path
    assert not list(root.glob("*.md"))


def test_methods():
    assert list(SRC.rglob("*.py"))
"""
    assert sorted(tree_scans("tests/test_x.py", text), key=lambda s: s.key) == [
        Scan("assign:PKGS", "src/pkg/lang", "*"),
        Scan("def:test_glob", "docs", "*.md"),
        Scan("def:test_methods", "src/pkg", "*.py"),
        Scan("def:test_walk", "tests/data", "*"),
    ]
    # an imported in-repo package's __file__ (md2xarticle's architecture test)
    pkg = b"import pkg\nfrom pathlib import Path\n\nPKG = Path(pkg.__file__).parent\n\n\n" \
          b"def test_layers():\n    assert list(PKG.rglob(\"*.py\"))\n"
    assert tree_scans("tests/test_arch.py", pkg, ["src/pkg/__init__.py"]) == [
        Scan("def:test_layers", "src/pkg", "*.py")]
    assert tree_scans("tests/test_arch.py", pkg) == []


def test_a_scan_selects_only_the_tests_that_walk():
    """card 1410: a new module runs the scanning test of a test file, not its others."""
    t = b"""from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


def test_scan():
    assert all(p.read_text() for p in SRC.rglob("*.py"))


def test_other():
    assert True
"""
    head = {"tests/test_x.py": t, "src/new.py": b"X = 1\n"}
    n = select_nodes(["src/new.py"], ["tests/test_x.py"], ["src/new.py", "tests/test_x.py"],
                     {}, head, {}, {}, {"src/new.py": ("tests/test_x.py",)})
    assert n.nodes == ("tests/test_x.py::test_scan",) and n.whole == ()


# --- precision: what a name can and cannot reach (Auditor's 48-file rerun) ---------

def test_a_renamed_test_file_seeds_nothing_outside_itself():
    # tests/test_old.py -> tests/test_new.py; nobody imports a test, so the old file's
    # names (here `add`, which it defines as a helper) select no other test
    old = b"def add(a, b):\n    return 0\n\n\ndef test_old():\n    assert add(1, 2) == 0\n"
    new = old.replace(b"test_old", b"test_new")
    base = {"lib.py": LIB, "tests/test_lib.py": TESTS, "tests/test_old.py": old}
    head = {"lib.py": LIB, "tests/test_lib.py": TESTS, "tests/test_new.py": new}
    n = select_nodes(["tests/test_new.py", "tests/test_old.py"], ["tests/test_lib.py", "tests/test_new.py"],
                     ["tests/test_lib.py", "tests/test_new.py", "tests/test_old.py"], base, head, {})
    assert n.nodes == ("tests/test_new.py::test_new",)


def test_a_method_is_reached_as_an_attribute_not_by_a_bare_name():
    lib = LIB + b"\n\nclass Cmd:\n    def run(self):\n        return 1\n"
    tests = TESTS + b"\n\ndef run():\n    return 2\n\n\ndef test_own_run():\n    assert run() == 2\n" \
        b"\n\ndef test_cmd():\n    from lib import Cmd\n    assert Cmd().run() == 1\n"
    n = _pick(lib, lib.replace(b"return 1", b"return 3"), tests)
    assert n.nodes == ("tests/test_lib.py::test_cmd",)


def test_an_import_reaches_the_names_it_takes_not_its_module_path():
    # `from pkg.lib import add` uses `add`; a helper named `pkg` elsewhere is not it
    tests = b"from pkg.lib import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    lib = b"def pkg():\n    return 1\n\n\ndef other():\n    return 2\n"
    head = {"pkg/lib.py": lib.replace(b"return 1", b"return 5"), "tests/test_lib.py": tests}
    base = {"pkg/lib.py": lib, "tests/test_lib.py": tests}
    n = select_nodes(["pkg/lib.py"], ["tests/test_lib.py"], ["pkg/lib.py", "tests/test_lib.py"],
                     base, head, {"pkg/lib.py": {"tests/test_lib.py"}})
    assert n.nodes == ()


def test_a_dropped_import_reaches_only_importers_that_take_it_from_here():
    errs = b"class Oops(Exception):\n    pass\n"
    cmd = b"from errs import Oops\nfrom lib import add\n\n\ndef go():\n    return add(1, 2)\n"
    tests = (b"from errs import Oops\nfrom cmd import go\n\n\ndef test_go():\n    assert go() == 3\n"
             b"\n\ndef test_oops():\n    assert issubclass(Oops, Exception)\n")
    files = {"errs.py": errs, "lib.py": LIB, "cmd.py": cmd, "tests/test_cmd.py": tests}
    head = {**files, "cmd.py": cmd.replace(b"from errs import Oops\n", b"")}
    rev = {"cmd.py": {"tests/test_cmd.py"}, "errs.py": {"cmd.py", "tests/test_cmd.py"}}
    sel = (["cmd.py"], ["tests/test_cmd.py"], ["cmd.py", "tests/test_cmd.py"])
    # test_oops takes Oops from errs, which did not change
    assert select_nodes(*sel, files, head, rev).nodes == ()
    # an importer that takes Oops from cmd sees it go
    takes = tests.replace(b"from errs import Oops", b"from cmd import Oops")
    n = select_nodes(*sel, {**files, "tests/test_cmd.py": takes}, {**head, "tests/test_cmd.py": takes}, rev)
    assert n.nodes == ("tests/test_cmd.py::test_oops",)


def test_a_method_a_framework_base_calls_reaches_its_class_users():
    # argparse runs error(); the caller names only the class
    lib = b"import argparse\n\n\nclass P(argparse.ArgumentParser):\n    def error(self, m):\n        raise SystemExit(2)\n"
    tests = b"from lib import P\n\n\ndef test_p():\n    assert P()\n"
    head = {"lib.py": lib.replace(b"SystemExit(2)", b"SystemExit(3)"), "tests/test_lib.py": tests}
    base = {"lib.py": lib, "tests/test_lib.py": tests}
    n = select_nodes(["lib.py"], ["tests/test_lib.py"], ["lib.py", "tests/test_lib.py"], base, head,
                     {"lib.py": {"tests/test_lib.py"}})
    assert n.nodes == ("tests/test_lib.py::test_p",)


# the direct set across plugins (0.2.3): one plugin's change selects its own tests only
PLUG = {
    "app/__init__.py": b"",
    "app/go.py": b"class Go:\n    def extract(self, s):\n        return _strings(s)\n\n\n"
                 b"def _strings(s):\n    return s.upper()\n",
    "app/kt.py": b"class Kt:\n    def extract(self, s):\n        return _strings(s)\n\n\n"
                 b"def _strings(s):\n    return s.lower()\n",
    "app/registry.py": b"from app.go import Go\nfrom app.kt import Kt\n\n"
                       b"TABLE = (dict(name='go', ext='.go', x=Go()), dict(name='kotlin', ext='.kt', x=Kt()))\n\n\n"
                       b"def pick(path):\n    return [e for e in TABLE if path.endswith(e['ext'])][0]['x'].extract(path)\n",
    "tests/test_go.py": b"from app.registry import pick\n\n\ndef test_go():\n    assert pick('a.go') == 'A.GO'\n",
    "tests/test_kt.py": b"from app.registry import pick\n\n\ndef test_kt():\n    assert pick('A.kt') == 'a.kt'\n",
    "tests/test_any.py": b"from app.registry import pick\n\n\ndef test_any(ext):\n    assert pick('a' + ext)\n",
}


def _plug(path, old, new, cautious=False):
    head = {**PLUG, path: PLUG[path].replace(old, new)}
    rev = {"app/kt.py": {"app/registry.py"}, "app/go.py": {"app/registry.py"},
           "app/registry.py": {"tests/test_go.py", "tests/test_kt.py", "tests/test_any.py"}}
    tests = ["tests/test_go.py", "tests/test_kt.py", "tests/test_any.py"]
    return select_nodes([path], tests, [path, "app/registry.py", *tests], PLUG, head,
                        {k: set(v) for k, v in _closure_rev(rev).items()}, cautious=cautious)


def _closure_rev(rev):
    out = {k: set(v) for k, v in rev.items()}
    for k in out:
        todo = list(out[k])
        while todo:
            x = todo.pop()
            for y in rev.get(x, ()):
                if y not in out[k]:
                    out[k].add(y)
                    todo.append(y)
    return out


def test_one_plugins_change_selects_only_tests_that_name_its_key():
    n = _plug("app/kt.py", b"s.lower()", b"s.casefold()")
    assert n.nodes == ("tests/test_kt.py::test_kt",)


def test_a_method_many_classes_define_reaches_through_its_class_only():
    n = _plug("app/kt.py", b"return _strings(s)", b"return _strings(s) or s")
    assert n.nodes == ("tests/test_kt.py::test_kt",)


def test_a_private_namesake_in_another_module_is_not_reached():
    n = _plug("app/go.py", b"s.upper()", b"s.swapcase()")
    assert n.nodes == ("tests/test_go.py::test_go",)


def test_the_table_itself_changing_reaches_every_user():
    n = _plug("app/registry.py", b"[0]['x']", b"[-1]['x']")
    assert set(n.nodes) == {"tests/test_go.py::test_go", "tests/test_kt.py::test_kt",
                            "tests/test_any.py::test_any"}


def test_polymorphic_names_include_builtin_methods():
    from rco.ci.nodes import parse, polymorphic
    m = parse(b"class Store:\n    def get(self, k):\n        return k\n\n    def only(self):\n        return 1\n")
    poly = polymorphic([m])
    assert ".get" in poly and ".only" not in poly


def test_prose_that_mentions_a_file_is_not_a_read_in_the_direct_set():
    lib = (b'def hint():\n    return "see BUILD.md, then run make"\n\n\n'
           b'def read():\n    return open("docs/BUILD.md").read()\n')
    tests = b"from lib import hint, read\n\n\ndef test_hint():\n    assert hint()\n\n\ndef test_read():\n    assert read()\n"
    src = {"lib.py": lib, "tests/test_lib.py": tests, "docs/BUILD.md": b"x\n"}
    head = {**src, "docs/BUILD.md": b"y\n"}
    args = (["docs/BUILD.md"], ["tests/test_lib.py"], ["lib.py", "tests/test_lib.py"], src, head,
            {"lib.py": {"tests/test_lib.py"}}, {"docs/BUILD.md": ["lib.py"]})
    assert select_nodes(*args).nodes == ("tests/test_lib.py::test_read",)
    assert "tests/test_lib.py::test_read" in select_nodes(*args, cautious=True).nodes


def test_a_test_files_own_private_helper_carries_the_change():
    # the test reaches the change only through its own private helper
    lib = b"def scan(x):\n    return _fails(x)\n\n\ndef _fails(x):\n    return [x]\n"
    # it loads lib by path, so the import graph does not walk it (it is not in files)
    tests = (b"import importlib\n\n\ndef _head_in(repo):\n    return importlib.import_module('lib').scan(repo)\n\n\n"
             b"def test_scan():\n    assert _head_in(1)\n\n\ndef test_other():\n    assert True\n")
    head = {"lib.py": lib.replace(b"[x]", b"[]"), "tests/test_lib.py": tests}
    n = select_nodes(["lib.py"], ["tests/test_lib.py"], ["lib.py"],
                     {"lib.py": lib, "tests/test_lib.py": tests}, head, {})
    assert n.nodes == ("tests/test_lib.py::test_scan",)


def _edit(lib, test, old, new, extra=None, cautious=False):
    """Nodes picked when lib.py changes old to new and tests/test_t.py imports it."""
    base = {"lib.py": lib, "tests/test_t.py": test, **(extra or {})}
    head = {**base, "lib.py": lib.replace(old, new)}
    return select_nodes(["lib.py"], ["tests/test_t.py"], ["lib.py", "tests/test_t.py"], base, head,
                        {"lib.py": {"tests/test_t.py"}}, cautious=cautious).nodes


def test_a_module_function_named_like_a_builtin_method_is_not_a_str_method_call():
    lib = b"def index(x):\n    return [x]\n"
    test = (b"from lib import index\n\n\ndef test_str():\n    assert 'ab'.index('b') == 1\n\n\n"
            b"def test_module():\n    assert index(1)\n")
    assert _edit(lib, test, b"[x]", b"[x, x]") == ("tests/test_t.py::test_module",)
    assert "tests/test_t.py::test_str" in _edit(lib, test, b"[x]", b"[x, x]", cautious=True)


def test_a_name_a_class_defines_as_a_field_is_not_a_call_of_a_module_function():
    lib = b"def source(x):\n    return x\n"
    model = b"from dataclasses import dataclass\n\n\n@dataclass\nclass Row:\n    source: str\n"
    test = (b"import lib\nfrom model import Row\n\n\ndef test_field():\n    assert Row('a').source == 'a'\n\n\n"
            b"def test_module():\n    assert lib.source(1)\n")
    got = _edit(lib, test, b"return x", b"return x + 0", {"model.py": model})
    assert got == ("tests/test_t.py::test_module",)
    wide = _edit(lib, test, b"return x", b"return x + 0", {"model.py": model}, cautious=True)
    assert "tests/test_t.py::test_field" in wide


def test_a_string_or_keyword_naming_a_function_is_not_a_call_in_the_direct_set():
    lib = b"def tokens(x):\n    return [x]\n"
    test = (b"from lib import tokens\n\n\ndef test_key():\n    assert {'tokens': 1}['tokens'] == 1\n\n\n"
            b"def test_keyword():\n    assert dict(tokens=1)\n\n\ndef test_call():\n    assert tokens(1)\n\n\n"
            b"def test_named():\n    assert getattr(__import__('lib'), 'tokens')\n")
    got = _edit(lib, test, b"[x]", b"[x, x]")
    assert "tests/test_t.py::test_call" in got and "tests/test_t.py::test_named" in got
    assert "tests/test_t.py::test_key" not in got and "tests/test_t.py::test_keyword" not in got
    wide = _edit(lib, test, b"[x]", b"[x, x]", cautious=True)
    assert wide == ("tests/test_t.py",)  # the computed import runs the file whole


def test_a_namesake_another_module_defines_and_imports_is_not_the_changed_function():
    lib = b"def helper(x):\n    return x\n"
    other = b"def helper(x):\n    return -x\n"
    test = (b"from other import helper\n\n\ndef test_other():\n    assert helper(1)\n")
    assert _edit(lib, test, b"return x", b"return x + 0", {"other.py": other}) == ()


def test_a_namesake_imported_inside_a_function_is_not_the_changed_function():
    lib = b"def helper(x):\n    return x\n"
    other = b"def helper(x):\n    return -x\n"
    body = b"import lib\n\n\ndef test_run():\n    from %s import helper\n    assert helper(1)\n"
    assert _edit(lib, body % b"other", b"return x", b"return x + 0", {"other.py": other}) == ()
    assert _edit(lib, body % b"lib", b"return x", b"return x + 0", {"other.py": other}) == (
        "tests/test_t.py::test_run",)


def test_a_method_of_a_private_class_reaches_through_the_code_that_builds_it():
    lib = (b"class _Parser:\n    def next(self):\n        return 1\n\n\n"
           b"def parse():\n    return _Parser().next()\n")
    test = (b"from lib import parse\n\n\ndef test_parse():\n    assert parse()\n\n\n"
            b"def test_iter():\n    assert next(iter([1])) == 1\n    class It:\n        def next(self):\n            return 1\n"
            b"    assert It().next()\n")
    assert _edit(lib, test, b"return 1\n\n\ndef parse", b"return 2\n\n\ndef parse") == ("tests/test_t.py::test_parse",)


def test_a_method_of_a_test_files_helper_class_reaches_through_its_class():
    # card 1518: a helper class in one test file (`World.run` calls the changed code) and
    # another test file that imports it. The method's name (`.need`) is not followed to
    # every `x.need` (an `args.need` read): on the-mill that pulled 530 of 738 test files into a 1-file change.
    lib = b"def cli():\n    return 1\n\n\ndef other(args):\n    return args.need\n"
    world = (b"import lib\n\n\nclass World:\n    def run(self):\n        return lib.cli()\n\n"
             b"    def need(self):\n        return self.run()\n\n\n"
             b"def test_world():\n    assert World().need()\n")
    user = b"from tests.test_a import World\n\n\ndef test_user():\n    assert World().need()\n"
    bystander = (b"import types\nimport lib\n\n\ndef test_other():\n"
                 b"    assert lib.other(types.SimpleNamespace(need=1))\n")
    base = {"lib.py": lib, "tests/test_a.py": world, "tests/test_b.py": user, "tests/test_c.py": bystander}
    head = {**base, "lib.py": lib.replace(b"return 1", b"return 3")}
    tests = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]
    rev = {"lib.py": {"tests/test_a.py", "tests/test_c.py"}, "tests/test_a.py": {"tests/test_b.py"}}

    def nodes(cautious):
        return select_nodes(["lib.py"], tests, ["lib.py", *tests], base, head, rev, cautious=cautious).nodes

    assert nodes(False) == ("tests/test_a.py::test_world", "tests/test_b.py::test_user")
    assert "tests/test_c.py::test_other" in nodes(True)


def test_a_code_parameter_named_like_a_fixture_does_not_ask_for_it():
    # card 1518: pytest fills fixtures only in tests, conftests and fixture modules. A
    # library function with a parameter `desk` is not reached by a tainted fixture `desk`.
    lib = b"def cli():\n    return 1\n\n\ndef path_for(desk):\n    return desk\n"
    test = (b"import pytest\nimport lib\n\n\n"
            b"@pytest.fixture\ndef desk():\n    return lib.cli()\n\n\n"
            b"def test_desk(desk):\n    assert desk\n\n\n"
            b"def test_path():\n    assert lib.path_for('a')\n")
    assert _edit(lib, test, b"return 1", b"return 2") == ("tests/test_t.py::test_desk",)


def test_another_modules_private_name_is_not_a_nested_helper_here():
    # card 1518: a test helper `_run` reaches the change; a library function with its own
    # nested `def _run` does not call that helper.
    lib = b"def cli():\n    return 1\n\n\ndef apply():\n    def _run(x):\n        return x\n    return _run(2)\n"
    test = (b"import lib\n\n\ndef _run():\n    return lib.cli()\n\n\n"
            b"def test_run():\n    assert _run()\n\n\ndef test_apply():\n    assert lib.apply()\n")
    assert _edit(lib, test, b"return 1", b"return 2") == ("tests/test_t.py::test_run",)


# --- card 1546: Django S4-dj (a slugify change) missed the template filter tests and
# --- selected unrelated management/staticfiles tests ------------------------------------

def test_a_test_class_on_a_test_case_subclass_base_is_picked():
    # `"TestCase" in bases` was set membership: only a base named exactly TestCase
    # counted, so `class SlugifyTests(SimpleTestCase)` was no test class.
    base = {"lib.py": b"def slug(x):\n    return x\n",
            "tests/test_slug.py": (b"from lib import slug\n\n\nclass SimpleTestCase:\n    pass\n\n\n"
                                   b"class SlugTests(SimpleTestCase):\n    def test_slug(self):\n"
                                   b"        assert slug('a')\n")}
    head = {**base, "lib.py": b"def slug(x):\n    return x.strip()\n"}
    files = ["lib.py", "tests/test_slug.py"]
    n = select_nodes(["lib.py"], ["tests/test_slug.py"], files, base, head,
                     {"lib.py": {"tests/test_slug.py"}})
    assert n.nodes == ("tests/test_slug.py::SlugTests::test_slug",)


def test_an_aliased_import_beside_a_namesake_definition_carries_the_change():
    # filters.py imports `slug as _slug` and defines its own `slug` wrapper. The import
    # uses lib's slug, not the namesake defined here, and binds the alias `_slug`.
    lib = b"def slug(x):\n    return x\n"
    filters = (b"from lib import slug as _slug\n\n\ndef slug(value):\n    return _slug(value)\n")
    test = (b"from filters import slug\n\n\nclass TestFilters:\n    def test_slug(self):\n"
            b"        assert slug('a')\n")
    other = b"from filters import slug\n\n\ndef test_other():\n    assert True\n"
    base = {"lib.py": lib, "filters.py": filters, "tests/test_filters.py": test,
            "tests/test_plain.py": other}
    head = {**base, "lib.py": b"def slug(x):\n    return x.strip()\n"}
    tests = ["tests/test_filters.py", "tests/test_plain.py"]
    rev = {"lib.py": {"filters.py"}, "filters.py": set(tests)}
    n = select_nodes(["lib.py"], tests, ["lib.py", "filters.py", *tests], base, head, rev)
    assert n.nodes == ("tests/test_filters.py::TestFilters::test_slug",)


def test_a_directory_walk_in_a_method_does_not_taint_that_method_name_everywhere():
    # Django's compilemessages walks the repo in `Command.handle`; the bare `.handle`
    # then matched every `x.handle` in the repo (GEOSFunc, other commands).
    lib = b"def slug(x):\n    return x\n"
    walker = (b"import os\n\n\nclass Command:\n    def handle(self):\n"
              b"        for root, dirs, files in os.walk('.'):\n            pass\n")
    unrelated = (b"class Engine:\n    def run(self, x):\n        return x.handle()\n\n\n"
                 b"class OtherEngine:\n    def handle(self):\n        return 1\n")
    bystander = (b"from engines import Engine\n\n\ndef test_engine():\n"
                 b"    assert Engine().run(None) is None\n")
    base = {"lib.py": lib, "walker.py": walker, "engines.py": unrelated,
            "tests/test_engine.py": bystander}
    head = {**base, "lib.py": b"def slug(x):\n    return x.strip()\n"}
    tests = ["tests/test_engine.py"]
    rev = {"engines.py": {"tests/test_engine.py"}}
    scans = {"lib.py": ["walker.py"]}
    files = [*base]
    n = select_nodes(["lib.py"], tests, files, base, head, rev, {}, scans, list(base))
    assert "tests/test_engine.py::test_engine" not in n.nodes
