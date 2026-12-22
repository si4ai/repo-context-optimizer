"""ci/run_selected_tests.py: rco tests picks the pytest subset."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ci.run_selected_tests import decide, run  # noqa: E402


def test_docs_only_runs_nothing():
    mode, tests, reason = decide(
        {"select": "none", "tests": [], "changed": ["README.md"], "docs": ["README.md"]}
    )
    assert mode == "none" and tests == []
    assert "no tests" in reason


def test_source_change_with_empty_list_falls_back_to_all():
    mode, tests, reason = decide(
        {"select": "none", "tests": [], "changed": ["src/rco/cli.py"], "docs": []}
    )
    assert mode == "all" and tests == []
    assert "source change" in reason


def test_unknown_or_missing_select_falls_back_to_all():
    mode, _, reason = decide({"select": "maybe", "tests": ["tests/test_a.py"]})
    assert mode == "all" and "unknown select" in reason
    mode, _, reason = decide({"tests": ["tests/test_a.py"]})
    assert mode == "all"


def test_files_pytest_cannot_run_are_not_passed_to_it():
    sel = {"select": "tests", "changed": [], "docs": [],
           "tests": ["tests/test_a.py", "tests/fixtures/contracts/java/app/Cli.java"]}
    mode, tests, reason = decide(sel)
    assert mode == "tests" and tests == ["tests/test_a.py"]
    assert "1 more are not pytest files" in reason


def test_a_selection_of_only_files_pytest_cannot_run_falls_back_to_all():
    mode, tests, reason = decide({"select": "tests", "changed": [], "docs": [],
                                  "tests": ["tests/fixtures/contracts/kotlin/Cli.kt"]})
    assert mode == "all" and tests == []
    assert "cannot run" in reason


def test_named_tests_are_a_subset():
    mode, tests, reason = decide(
        {
            "select": "tests",
            "tests": ["tests/test_cli.py"],
            "changed": ["src/rco/cli.py"],
        }
    )
    assert mode == "tests" and tests == ["tests/test_cli.py"]
    assert "1 test file" in reason


def test_run_all_from_infra_reason():
    mode, tests, reason = decide(
        {
            "select": "all",
            "tests": [],
            "reasons": ["pyproject.toml: test config or infra, so every test may see it"],
            "changed": ["pyproject.toml"],
        }
    )
    assert mode == "all" and tests == []
    assert "every test" in reason
    assert "pyproject.toml" in reason


def test_planted_failure_in_one_module_is_caught_by_the_subset(tmp_path):
    """A one-module change runs a subset and still catches a planted failure."""
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_target.py").write_text(
        "def test_planted_failure():\n    assert False, 'planted'\n",
        encoding="utf-8",
    )
    (tests / "test_other.py").write_text(
        "def test_other_also_fails():\n    assert False, 'should not run'\n",
        encoding="utf-8",
    )
    report = {
        "select": "tests",
        "tests": ["tests/test_target.py"],
        "changed": ["src/target.py"],
        "docs": [],
    }

    def loader(_base, _head, _repo):
        return report, ""

    # The subset must run, fail on the planted assertion, and not collect the other file.
    collect = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests/test_target.py"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert collect.returncode == 0, collect.stdout + collect.stderr
    assert "test_target.py" in collect.stdout
    assert "test_other.py" not in collect.stdout

    rc = run("aa", "bb", tmp_path, ["-q"], loader=loader)
    assert rc == 1


def test_loader_error_falls_back_and_runs_pytest(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    def loader(_base, _head, _repo):
        return None, "rco tests failed (boom); running every test"

    rc = run("aa", "bb", tmp_path, ["-q"], loader=loader)
    assert rc == 0


def test_real_github_step_summary_is_left_untouched(tmp_path, outer_github_step_summary):
    """run() must not append fixture blocks to the outer CI summary file."""
    assert "GITHUB_STEP_SUMMARY" not in os.environ
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8"
    )

    def loader(_base, _head, _repo):
        return None, "rco tests failed (boom); running every test"

    rc = run("aa", "bb", tmp_path, ["-q"], loader=loader)
    assert rc == 0
    assert outer_github_step_summary.read_text(encoding="utf-8") == "OUTER\n"


def test_describe_env_lists_the_digest_and_every_component(tmp_path):
    from ci.run_selected_tests import describe_env
    repo = tmp_path / "r"
    repo.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@invalid"}
    for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "x"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env, capture_output=True)
    # the tree under test supplies rco: its src goes first on PYTHONPATH
    os.symlink(ROOT / "src", repo / "src")
    text = describe_env(repo, "environment before the tests")
    lines = text.splitlines()
    assert lines[0] == "environment before the tests"
    assert lines[1].startswith("env digest ") and lines[1] != "env digest None"
    names = [ln.split()[0] for ln in lines[2:]]
    assert "os" in names and "arch" in names and "env:TZ" in names


def test_summary_says_why_a_record_did_not_skip(tmp_path, capsys):
    report = {"select": "tests", "tests": ["tests/test_a.py"], "changed": ["a.py"], "docs": [],
              "passed": {"mode": "full", "records": 3,
                         "reason": "no --passed record has this environment (env0123456789abcdef)"}}
    run("aa", "bb", tmp_path, ["--collect-only", "-q"], loader=lambda *_: (report, ""))
    out = capsys.readouterr().out
    assert "pass record: full (no --passed record has this environment (env0123456789abcdef))" in out


def test_only_a_run_of_every_test_records_a_full_pass(tmp_path, monkeypatch):
    """The direct set is not every test: after it, or with no note of the run, the record
    is narrowed (skips the same tree, never the base of a later selection)."""
    import ci.run_selected_tests as R
    (tmp_path / ".git").mkdir()
    calls = []
    monkeypatch.setattr(R.subprocess, "run", lambda cmd, **k: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    monkeypatch.setattr(R, "describe_env", lambda *a: "env")

    def flags(mode):
        calls.clear()
        if mode:
            R.kind_file(tmp_path).write_text(mode + "\n", encoding="utf-8")
        R.record(tmp_path)
        return calls[0]

    assert "--full" not in flags(None)
    assert "--full" not in flags("tests")
    assert "--full" not in flags("none")
    assert "--full" in flags("all")


def test_run_notes_what_ran_for_the_record(tmp_path, monkeypatch):
    import ci.run_selected_tests as R
    (tmp_path / ".git").mkdir()
    report = {"select": "tests", "tests": ["tests/test_a.py"], "changed": ["a.py"], "docs": []}
    run("aa", "bb", tmp_path, ["--collect-only", "-q"], loader=lambda *_: (report, ""))
    assert R.kind_file(tmp_path).read_text().strip() == "tests"
    run("aa", "bb", tmp_path, ["--collect-only", "-q"], loader=lambda *_: (None, "rco failed"))
    assert R.kind_file(tmp_path).read_text().strip() == "all"


def test_os_selection_runs_the_selected_files():
    from ci.run_selected_tests import decide_os

    mode, tests, reason = decide_os({"select": "tests", "tests": ["tests/test_a.py", "tests/b_test.go"]}, "windows")
    assert mode == "tests" and tests == ["tests/test_a.py"]
    assert "--os windows" in reason


def test_os_selection_with_empty_list_runs_nothing_not_everything():
    from ci.run_selected_tests import decide_os

    for report in ({"select": "none", "tests": []}, {"select": "tests", "tests": []},
                   {"select": "tests", "tests": ["pkg/foo_test.go"]}):
        mode, tests, reason = decide_os(report, "macos")
        assert mode == "none" and tests == []
        assert "no tests" in reason


def test_os_selection_unknown_select_falls_back_to_all():
    from ci.run_selected_tests import decide_os

    mode, _, reason = decide_os({"select": "all", "tests": []}, "windows")
    assert mode == "all" and "unknown select" in reason


def test_os_run_with_empty_selection_does_not_start_pytest(tmp_path, monkeypatch):
    import ci.run_selected_tests as rst

    calls = []
    monkeypatch.setattr(rst.subprocess, "run", lambda *a, **k: calls.append(a) or None)
    rc = rst.run_os("windows", tmp_path, [], loader=lambda _os, _repo: ({"select": "none", "tests": []}, ""))
    assert rc == 0 and calls == []


def test_os_loader_error_falls_back_and_runs_pytest(tmp_path):
    from ci.run_selected_tests import run_os

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    rc = run_os("macos", tmp_path, ["-q"],
                loader=lambda _os, _repo: (None, "rco tests --os macos failed (boom); running every test"))
    assert rc == 0


def test_os_flag_on_this_repo_selects_a_subset():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "ci" / "run_selected_tests.py"), "--os", "windows", "--", "--collect-only", "-q"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert "rco tests --os windows selected" in proc.stdout
    picked = int(proc.stdout.split("--os windows selected ")[1].split(" ")[0])
    everything = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"],
                                cwd=ROOT, capture_output=True, text=True, check=False)
    total = int(everything.stdout.strip().splitlines()[-1].split(" ")[0])
    collected = int(proc.stdout.strip().splitlines()[-1].split(" ")[0])
    assert 0 < picked and collected < total
