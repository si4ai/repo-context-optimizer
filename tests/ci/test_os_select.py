"""Cards 1618 and 1625: rco tests --os linux|windows|macos, OS-dependent test selection for every language."""
import collections
import json

import pytest

from rco import cli
from rco.ci.os_select import classify, file_facts
from rco.core import fixture, gitread

FILES = {
    # python
    "src/pkg/__init__.py": "",
    "src/pkg/pure.py": "def add(a, b):\n    return a + b\n",
    "src/pkg/proc.py": "import subprocess\n\n\ndef run(cmd):\n    return subprocess.run(cmd)\n",
    "src/pkg/fs_windows.py": "def sep():\n    return '\\\\'\n",
    "tests/conftest.py": "import os\n",
    "tests/test_pure.py": "from pkg.pure import add\nfrom pkg.proc import run\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    "tests/test_proc.py": "import subprocess\n\n\ndef test_run():\n    assert subprocess.run\n",
    "tests/helpers.py": "import socket\n",
    "tests/test_chmod.py": "import os\n\n\ndef test_c():\n    os.chmod('x', 0o600)\n",
    "tests/test_shell.py": "import subprocess\n\n\ndef test_s():\n    subprocess.run('ls', shell=True)\n",
    "tests/test_uses_test.py": "from tests.test_chmod import test_c\n\n\ndef test_u():\n    assert test_c\n",
    "tests/test_runner.py": "import subprocess\nfrom pkg.proc import run\nfrom pkg.pure import add\n\n\n"
                            "def test_r():\n    assert run and add and subprocess\n",
    "tests/test_helper.py": "from tests.helpers import socket\n\n\ndef test_h():\n    assert socket\n",
    "tests/test_win.py": "import pytest\n\n\npytestmark = pytest.mark.windows_only\ndef test_w():\n    assert True\n",
    "tests/test_mac.py": "# rco:os=macos\ndef test_m():\n    assert True\n",
    "tests/test_annot.py": "# rco:os=sensitive\ndef test_a():\n    assert True\n",
    "tests/test_skip.py": "import os\nimport pytest\n\n\n"
                           "skip_posix = pytest.mark.skipif(os.name == 'nt', reason='posix')\ndef test_s():\n    assert True\n",
    "tests/test_marked.py": "import pytest\n\npytestmark = pytest.mark.skipif(os.name == 'nt', reason='posix')\n\n\n"
                             "def test_k():\n    assert True\n",
    "tests/test_winimpl.py": "from pkg.fs_windows import sep\n\n\ndef test_sep():\n    assert sep()\n",
    # go
    "go.mod": "module example.com/m\n",
    "calc/add.go": "package calc\n\nfunc Add(a, b int) int { return a + b }\n",
    "calc/add_test.go": "package calc\n\nimport \"testing\"\n\nfunc TestAdd(t *testing.T) {}\n",
    "calc/path_windows.go": "package calc\n\nfunc Sep() string { return \"x\" }\n",
    "calc/path_windows_test.go": "package calc\n\nimport \"testing\"\n\nfunc TestSep(t *testing.T) {}\n",
    "calc/exec_test.go": "package calc\n\nimport (\n\t\"os/exec\"\n\t\"testing\"\n)\n\n"
                          "var _ = exec.Command\n\nfunc TestExec(t *testing.T) {}\n",
    "calc/unix_test.go": "//go:build !windows\n\npackage calc\n\nimport \"testing\"\n\nfunc TestUnix(t *testing.T) {}\n",
    # rust
    "crates/c/src/lib.rs": "pub fn f() -> i32 { 1 }\n",
    "crates/c/tests/plain.rs": "#[test]\nfn plain() { assert_eq!(1, 1); }\n",
    "crates/c/tests/cfg.rs": "#![cfg(unix)]\n\n#[test]\nfn u() {}\n",
    "crates/c/tests/cmd.rs": "use std::process::Command;\n\n#[test]\nfn c() { let _ = Command::new(\"ls\"); }\n",
    # js
    "web/app.js": "export const a = 1;\n",
    "web/app.test.js": "import { a } from './app.js';\ntest('a', () => {});\n",
    "web/spawn.test.js": "const cp = require('child_process');\ntest('cp', () => {});\n",
    # c
    "c/lib.c": "int f(void) { return 1; }\n",
    "c/win_only.c": "#ifdef _WIN32\nint w(void) { return 1; }\n#endif\n",
}


PY_PLAIN = "tests/test_pure.py"


def _repo(tmp_path, name="r"):
    root, _ = fixture.make_repo(tmp_path / name, FILES)
    return root


def _run(root, *args, capsys):
    code = cli.main(["tests", "--repo", str(root), *args])
    out = capsys.readouterr()
    return code, out.out, out.err


def _json(root, *args, capsys):
    code, out, err = _run(root, *args, "--json", capsys=capsys)
    assert code == 0, err
    return json.loads(out)


def test_windows_and_macos_keep_os_sensitive_tests_only(tmp_path, capsys):
    root = _repo(tmp_path)
    win = _json(root, "--os", "windows", capsys=capsys)
    mac = _json(root, "--os", "macos", capsys=capsys)
    lin = _json(root, "--os", "linux", capsys=capsys)
    assert "tests/test_marked.py" not in win["tests"]  # module pytestmark skipif nt: unix
    for d in (win, mac):
        assert "tests/test_shell.py" in d["tests"]  # direct subprocess through a shell
        assert "tests/test_chmod.py" in d["tests"]  # direct file mode
        assert "tests/test_uses_test.py" not in d["tests"]  # imports a test file: no spread from tests
        for weak in ("tests/test_proc.py", "tests/test_runner.py"):
            assert weak not in d["tests"]  # spawns a program only: the smoke set covers it
        assert "tests/test_helper.py" in d["tests"]  # imports a test-side helper that imports socket
        assert "tests/test_annot.py" in d["tests"]  # rco:os=sensitive
        assert "tests/test_skip.py" in d["tests"]  # a function skipif on os.name: OS-sensitive, not unix
        for weak in ("calc/exec_test.go", "crates/c/tests/cmd.rs", "web/spawn.test.js"):
            assert weak not in d["tests"]  # os/exec, std::process, child_process: spawn only
        assert PY_PLAIN not in d["tests"]  # imports a production module that spawns: not spread
        assert "calc/add_test.go" not in d["tests"]
        assert "crates/c/tests/plain.rs" not in d["tests"]
        assert "web/app.test.js" not in d["tests"]
    assert "tests/test_win.py" in win["tests"] and "tests/test_win.py" not in mac["tests"]
    assert "calc/path_windows_test.go" in win["tests"] and "calc/path_windows_test.go" not in mac["tests"]
    assert "tests/test_mac.py" in mac["tests"] and "tests/test_mac.py" not in win["tests"]
    assert "tests/test_winimpl.py" in win["tests"]  # imports a production file named _windows
    # linux keeps everything but windows-only and macos-only tests
    assert PY_PLAIN in lin["tests"] and "tests/test_marked.py" in lin["tests"]
    assert "tests/test_proc.py" in lin["tests"] and "calc/exec_test.go" in lin["tests"]
    assert "tests/test_win.py" not in lin["tests"] and "tests/test_mac.py" not in lin["tests"]
    assert "calc/unix_test.go" in lin["tests"] and "calc/unix_test.go" in mac["tests"]
    assert "calc/unix_test.go" not in win["tests"]
    assert "crates/c/tests/cfg.rs" in mac["tests"] and "crates/c/tests/cfg.rs" not in win["tests"]
    assert len(win["tests"]) < len(lin["tests"])


def test_why_names_the_marker_api_or_chain(tmp_path, capsys):
    root = _repo(tmp_path)
    d = _json(root, "--os", "windows", capsys=capsys)
    why = d["why"]
    assert why["tests/test_shell.py"] == "os-sensitive: direct: shell=True"
    assert "tests/test_proc.py" not in why
    assert why["tests/test_helper.py"].startswith("os-sensitive: imports tests/helpers.py")
    assert "windows-only" in why["tests/test_win.py"] and "pytest.mark.windows_only" in why["tests/test_win.py"]
    assert "rco:os=macos" in _json(root, "--os", "macos", capsys=capsys)["why"]["tests/test_mac.py"]
    assert "file name" in why["calc/path_windows_test.go"]
    assert why["tests/test_winimpl.py"].startswith("os-sensitive: imports src/pkg/fs_windows.py")
    lin = _json(root, "--os", "linux", capsys=capsys)
    assert lin["why"][PY_PLAIN] == "os-independent"
    assert lin["why"]["tests/test_proc.py"] == "os-spawn: import subprocess"
    assert lin["why"]["calc/exec_test.go"].startswith("os-spawn: ")
    code, out, _ = _run(root, "--os", "windows", "--format", "markdown", "--explain", capsys=capsys)
    assert code == 0 and "`tests/test_shell.py`: os-sensitive: direct: shell=True" in out
    code, out, _ = _run(root, "--os", "windows", "--format", "markdown", capsys=capsys)
    assert "direct: shell=True" not in out


def _smoke_repo(tmp_path, smoke="\"tests/test_proc.py\", \"calc/exec_test.go\", \"tests/test_mac.py\""):
    root, _ = fixture.make_repo(tmp_path / "s", {**FILES, "rco.toml": f"[tests]\nos_smoke = [{smoke}]\n"})
    return root


def test_the_smoke_set_is_kept_on_windows_and_macos_only_when_the_test_fits(tmp_path, capsys):
    root = _smoke_repo(tmp_path)
    win = _json(root, "--os", "windows", capsys=capsys)
    mac = _json(root, "--os", "macos", capsys=capsys)
    assert win["smoke"] == ["calc/exec_test.go", "tests/test_proc.py"]
    assert mac["smoke"] == ["calc/exec_test.go", "tests/test_mac.py", "tests/test_proc.py"]
    for d in (win, mac):
        assert "tests/test_proc.py" in d["tests"]
        assert d["why"]["tests/test_proc.py"] == "os-spawn: import subprocess; kept: smoke set ([tests] os_smoke)"
        assert "tests/test_runner.py" not in d["tests"]  # spawn only and not in the smoke set
        assert d["widened_by"] == []
    assert "tests/test_mac.py" in mac["tests"] and "tests/test_mac.py" not in win["tests"]  # marked macOS only
    lin = _json(root, "--os", "linux", capsys=capsys)
    assert "smoke" not in lin and "tests/test_proc.py" in lin["tests"]
    code, out, _ = _run(root, "--os", "windows", "--format", "markdown", capsys=capsys)
    assert code == 0 and "smoke set kept: " in out


def test_no_smoke_config_keeps_no_smoke_tests(tmp_path, capsys):
    d = _json(_repo(tmp_path), "--os", "windows", capsys=capsys)
    assert d["smoke"] == [] and d["widened_by"] == []


def test_smoke_set_skips_a_change_that_selects_no_test(tmp_path, capsys):
    root = _smoke_repo(tmp_path)
    base = gitread.resolve(root, "HEAD")
    fixture.commit(root, {"README.md": "docs only\n"})
    d = _json(root, base, "HEAD", "--os", "windows", capsys=capsys)
    assert d["tests"] == [] and d["select"] == "none" and d["smoke"] == []
    fixture.commit(root, {"src/pkg/pure.py": "def add(a, b):\n    return b + a\n"})
    d = _json(root, "HEAD~1", "HEAD", "--os", "windows", capsys=capsys)
    assert "tests/test_proc.py" in d["tests"]  # the change selects a test: the smoke set rides along
    assert "tests/test_proc.py" in d["nodes"]
    assert d["widened_by"] == [] and "tests/test_runner.py" not in d["tests"]


def test_a_changed_os_boundary_file_widens_to_the_spawn_tests_the_change_selects(tmp_path, capsys):
    root = _repo(tmp_path)
    base = gitread.resolve(root, "HEAD")
    fixture.commit(root, {"src/pkg/pure.py": "def add(a, b):\n    return b + a\n"})
    d = _json(root, base, "HEAD", "--os", "windows", capsys=capsys)
    assert "tests/test_runner.py" not in d["tests"] and d["widened_by"] == []  # pure.py has no OS signal
    mid = gitread.resolve(root, "HEAD")
    fixture.commit(root, {"src/pkg/proc.py": "import subprocess\n\n\ndef run(cmd):\n    return subprocess.run(cmd, text=True)\n"})
    for os_name in ("windows", "macos"):
        w = _json(root, mid, "HEAD", "--os", os_name, capsys=capsys)
        assert w["widened_by"] == ["src/pkg/proc.py"]
        assert "tests/test_runner.py" in w["tests"] and "tests/test_runner.py::test_r" in w["nodes"]
        assert w["why"]["tests/test_runner.py"] == (
            "os-spawn: import subprocess; kept: the change touches OS-boundary src/pkg/proc.py")
        assert "tests/test_proc.py" not in w["tests"]  # the change does not select it
        assert PY_PLAIN not in w["tests"]  # OS-independent tests never widen in
    # a changed test file with its own OS signal is a boundary file too
    fixture.commit(root, {"tests/test_runner.py": FILES["tests/test_runner.py"] + "\n\ndef test_r2():\n    assert subprocess\n"})
    w = _json(root, "HEAD~1", "HEAD", "--os", "windows", capsys=capsys)
    assert w["widened_by"] == ["tests/test_runner.py"] and "tests/test_runner.py" in w["tests"]
    # without a change there is nothing to widen by
    assert _json(root, "--os", "windows", capsys=capsys)["widened_by"] == []


def test_list_is_one_path_per_line_and_json_is_default(tmp_path, capsys):
    root = _repo(tmp_path)
    code, out, err = _run(root, "--os", "macos", "--list", capsys=capsys)
    assert code == 0
    lines = out.splitlines()
    assert lines and all(l and not l.startswith("{") for l in lines)
    assert lines == _json(root, "--os", "macos", capsys=capsys)["nodes"]
    assert "--os macos" in err
    d = _json(root, "--os", "linux", capsys=capsys)
    assert d["schema"] == "rco.tests.os/1" and d["select"] == "tests" and "diff" not in d


def test_composes_with_a_change(tmp_path, capsys):
    root = _repo(tmp_path)
    base = gitread.resolve(root, "HEAD")
    fixture.commit(root, {"src/pkg/pure.py": "def add(a, b):\n    return b + a\n",
                          "src/pkg/proc.py": "import subprocess\n\n\ndef run(cmd):\n    return subprocess.run(cmd, check=True)\n"})
    plain = _json(root, base, "HEAD", capsys=capsys)
    assert PY_PLAIN in plain["tests"]
    win = _json(root, base, "HEAD", "--os", "windows", capsys=capsys)
    assert win["diff"]["tests"] == plain["tests"]
    assert set(win["tests"]) <= set(plain["tests"])
    assert PY_PLAIN not in win["tests"]  # reached by the change, but OS-independent
    lin = _json(root, base, "HEAD", "--os", "linux", capsys=capsys)
    assert PY_PLAIN in lin["tests"]
    # uncommitted edits
    (root / "src/pkg/pure.py").write_text("def add(a, b):\n    return a + b + 0\n")
    w = _json(root, "--worktree", "--os", "windows", capsys=capsys)
    assert PY_PLAIN not in w["tests"] and "diff" in w


def test_usage_errors(tmp_path, capsys):
    root = _repo(tmp_path)
    assert _run(root, "--explain", capsys=capsys)[0] == 2
    assert _run(root, "--os", "windows", "--record", capsys=capsys)[0] == 2
    assert _run(root, "--os", "solaris", capsys=capsys)[0] == 2


def test_help_documents_os_and_explain(capsys):
    assert cli.main(["tests", "--help"]) == 0
    out = capsys.readouterr().out
    assert "--os {linux,windows,macos}" in out and "--explain" in out


def test_reads_each_blob_at_most_once_and_warm_reads_none(tmp_path, capsys, monkeypatch):
    root = _repo(tmp_path)
    got: list[str] = []
    real = gitread._read_blobs

    def counted(r, want):
        got.extend(want)
        return real(r, want)

    monkeypatch.setattr(gitread, "_read_blobs", counted)
    cold = []
    for args in (["--os", "windows"], ["--os", "linux"], ["HEAD", "--os", "macos"]):
        got.clear()
        _json(root, *args, capsys=capsys)
        cold.append(len(got))  # the first run fills the store; later OS runs reuse its views
        assert [b for b, n in collections.Counter(got).items() if n > 1] == []
        got.clear()
        _json(root, *args, capsys=capsys)
        assert got == []
    assert cold[0] > 0, "the cold run read nothing"


def test_os_select_without_diff_works_without_default_branch(tmp_path):
    import subprocess
    repo, _ = fixture.make_repo(tmp_path / "single", {
        "src/app.py": "def f():\n    return 1\n",
        "tests/test_plain.py": "def test_plain():\n    assert True\n",
        "tests/test_proc.py": "import subprocess\ndef test_proc():\n    assert subprocess\n",
    })
    subprocess.run(["git", "branch", "-m", "release/0.3.8"], cwd=repo, check=True)
    out = cli.main(["tests", "--os", "windows", "--repo", str(repo)])
    assert out == 0
