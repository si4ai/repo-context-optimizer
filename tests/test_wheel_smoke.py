"""Phase 2 step 6: the dist checks catch junk in the sdist and modules left out of the wheel.

CI's package job runs ci/check_dist.py on the real build and
ci/wheel_smoke.sh on the installed wheel; these tests pin the checker.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_dist", ROOT / "ci" / "check_dist.py")
check_dist = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_dist)

P = "repo_context_optimizer-0.1.0/"


def test_clean_sdist_list():
    names = [P + n for n in ("PKG-INFO", "README.md", "pyproject.toml", "src/rco/cli.py",
                             "tests/test_build.py", "tests/fixtures/py_basic/src/demo/core.py")]
    assert check_dist.sdist_findings(names) == []


def test_sdist_junk_and_private_paths():
    bad = [P + ".rco/rco.db", P + "work/notes.md", P + "src/rco/__pycache__/x.cpython-312.pyc",
           P + "dist/old.whl", P + "src/rco/cli.py.bak"]
    found = check_dist.sdist_findings(bad)
    for name in bad:
        assert any(name in f for f in found), name


def test_wheel_must_carry_every_module(tmp_path):
    src = tmp_path / "src"
    (src / "rco" / "store").mkdir(parents=True)
    for rel in ("rco/__init__.py", "rco/cli.py", "rco/store/__init__.py"):
        (src / rel).write_text("")
    assert check_dist.wheel_findings(["rco/__init__.py", "rco/cli.py", "rco/store/__init__.py"],
                                     src) == []
    assert check_dist.wheel_findings(["rco/__init__.py", "rco/cli.py"], src) == [
        "missing from wheel: rco/store/__init__.py"]


def test_the_sdist_must_carry_every_test_file(tmp_path):
    tests = tmp_path / "tests"
    (tests / "lang" / "go").mkdir(parents=True)
    (tests / "__pycache__").mkdir()
    for rel in ("test_a.py", "lang/__init__.py", "lang/go/test_edges.py", "__pycache__/x.pyc"):
        (tests / rel).write_text("")
    names = [P + "tests/test_a.py", P + "tests/lang/__init__.py", P + "tests/lang/go/test_edges.py"]
    assert check_dist.tests_findings(names, tests) == []
    assert check_dist.tests_findings(names[:1], tests) == [
        "missing from sdist: tests/lang/__init__.py", "missing from sdist: tests/lang/go/test_edges.py"]


def test_check_dist_usage_exit_2(tmp_path):
    p = subprocess.run([sys.executable, str(ROOT / "ci" / "check_dist.py"), str(tmp_path)],
                       capture_output=True)
    assert p.returncode == 2


def test_smoke_script_is_executable_and_strict():
    sh = ROOT / "ci" / "wheel_smoke.sh"
    text = sh.read_text()
    if os.name == "nt":
        # a Windows file system has no execute bit: check the mode git committed
        staged = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--stage", "ci/wheel_smoke.sh"],
                                capture_output=True, text=True)
        if staged.returncode != 0 or not staged.stdout:
            pytest.skip("needs a git checkout to read the committed file mode")
        assert staged.stdout.startswith("100755"), staged.stdout
    else:
        assert sh.stat().st_mode & 0o111
    assert "set -euo pipefail" in text and "expect 0" in text

@pytest.mark.parametrize("present,override,expected", [
    ([".si4ai-github/tools"], None, ".si4ai-github/tools"),
    ([".si4ai-tools"], None, ".si4ai-tools"),
    ([".si4ai-tools", ".si4ai-github/tools"], None, ".si4ai-tools"),
    ([".si4ai-tools", ".si4ai-github/tools", "custom"], "custom", "custom"),
    ([".si4ai-tools", ".si4ai-github/tools"], "missing", None),
    ([], None, None),
])
def test_check_dist_shared_tools_search_paths(tmp_path, present, override, expected):
    (tmp_path / "ci").mkdir()
    script = tmp_path / "ci" / "check_dist.py"
    script.write_bytes((ROOT / "ci" / "check_dist.py").read_bytes())
    for rel in present:
        tools = tmp_path / rel
        tools.mkdir(parents=True)
        (tools / "check_hygiene.py").write_text("", encoding="utf-8")
    env = dict(os.environ)
    env.pop("SI4AI_TOOLS", None)
    env.pop("PYTHONPATH", None)
    if override is not None:
        env["SI4AI_TOOLS"] = str(tmp_path / override)
    code = (
        "import pathlib, runpy, sys; "
        "m = runpy.run_path(sys.argv[1]); "
        "print(pathlib.Path(m['hygiene'].__file__).resolve().parent)"
    )
    p = subprocess.run([sys.executable, "-B", "-c", code, str(script)],
                       cwd=tmp_path, env=env, capture_output=True, text=True)
    if expected is None:
        assert p.returncode != 0
        assert "ModuleNotFoundError: No module named 'check_hygiene'" in p.stderr
    else:
        assert p.returncode == 0, p.stderr
        assert p.stdout.strip() == str((tmp_path / expected).resolve())
