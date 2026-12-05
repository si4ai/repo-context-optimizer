"""Behavior of ci/test_select.py, including a diff in a temporary git repo."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ci.test_select import (  # noqa: E402
    KNOWN_JOBS,
    ZERO_SHA,
    apply_event_jobs,
    targets_main,
    load_map,
    match_glob,
    range_from_env,
    select_jobs,
)

MAP = """
[[rule]]
paths = ["src/**/*.py", "tests/**/*.py"]
jobs = ["pytest"]

[[rule]]
paths = ["ci/test_select.py", "ci/test-select.toml"]
jobs = ["pytest"]

[[rule]]
paths = [".github/workflows/ci.yml", "src/**"]
jobs = ["package"]
"""

REAL = ROOT / "ci" / "test-select.toml"


def test_star_star_matches_zero_or_more_directories():
    assert match_glob("src/a.py", "src/**/*.py")
    assert match_glob("src/pkg/a.py", "src/**/*.py")
    assert not match_glob("src/a.txt", "src/**/*.py")


def test_single_star_stays_in_one_directory():
    assert match_glob("verify/spin/model.pml", "verify/spin/*.pml")
    assert not match_glob("verify/spin/sub/model.pml", "verify/spin/*.pml")
    assert match_glob("verify/spin/run.sh", "verify/spin/run.sh")


def test_union_of_matching_rules(tmp_path):
    rules, jobs = load_map(_map(tmp_path))
    assert jobs == ["package", "pytest"]
    chosen = select_jobs([".github/workflows/ci.yml", "README.md"], rules)
    assert chosen == {"package"}
    assert select_jobs(["README.md"], rules) == set()
    assert select_jobs(["src/pkg/app.py"], rules) == {"package", "pytest"}


def test_unknown_job_name_is_an_error(tmp_path):
    path = tmp_path / "map.toml"
    path.write_text('[[rule]]\npaths = ["README.md"]\njobs = ["lint"]\n', encoding="utf-8")
    with pytest.raises(Exception, match="unknown job name: lint"):
        load_map(path)


def test_spin_and_readme_ledger_are_not_path_selected():
    assert "spin" not in KNOWN_JOBS
    assert "readme_ledger" not in KNOWN_JOBS
    _rules, jobs = load_map(REAL)
    assert "spin" not in jobs
    assert "readme_ledger" not in jobs


def test_real_map_docs_only_selects_nothing():
    rules, _jobs = load_map(REAL)
    assert select_jobs(["README.md", "docs/github-setup.md", "CHANGELOG.md"], rules) == set()
    assert select_jobs(["verify/spin/README.md"], rules) == set()


def test_real_map_src_change_selects_code_jobs():
    rules, _jobs = load_map(REAL)
    chosen = select_jobs(["src/rco/cli.py"], rules)
    assert chosen == {
        "pytest",
        "package",
        "hidden_code_report",
        "notice_report",
        "diff_affected_report",
    }
    assert "pytest_windows" not in chosen


def test_real_map_watched_config_selects_config_tamper():
    rules, _jobs = load_map(REAL)
    chosen = select_jobs(["ci/test-select.toml"], rules)
    assert "config_tamper" in chosen
    assert "pytest" in chosen
    assert "pytest_windows" not in chosen
    assert "hidden_code_report" in chosen


def test_range_from_env_reads_each_event():
    assert range_from_env({"EVENT_NAME": "pull_request", "PR_BASE": "aa", "PR_HEAD": "bb"}) == (
        "aa",
        "bb",
    )
    assert range_from_env({"EVENT_NAME": "merge_group", "MQ_BASE": "cc", "MQ_HEAD": "dd"}) == (
        "cc",
        "dd",
    )
    assert range_from_env(
        {"EVENT_NAME": "push", "PUSH_BEFORE": "ee", "PUSH_AFTER": "ff"}
    ) == ("ee", "ff")
    assert range_from_env({"EVENT_NAME": "workflow_dispatch"}) is None


def test_temp_git_repo_diff(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "test")
    _write(repo / "README.md", "base\n")
    _write(repo / "src" / "app.py", "print(1)\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "base")
    base = _rev(repo)
    _write(repo / "src" / "app.py", "print(2)\n")
    _write(repo / "README.md", "changed\n")
    map_path = repo / "ci" / "test-select.toml"
    _write(map_path, MAP)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "head")
    head = _rev(repo)
    output = tmp_path / "output.txt"
    env = os.environ.copy()
    env["GITHUB_OUTPUT"] = str(output)
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "ci" / "test_select.py"),
            "--base",
            base,
            "--head",
            head,
            "--map",
            str(map_path),
        ],
        cwd=repo,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == ["package", "pytest"]
    lines = output.read_text(encoding="utf-8").splitlines()
    assert "pytest=true" in lines
    assert "package=true" in lines
    assert "config_tamper=false" in lines
    assert [line.split("=", 1)[0] for line in lines] == list(KNOWN_JOBS)


def test_from_env_dispatch_selects_nothing(tmp_path):
    output = tmp_path / "output.txt"
    env = os.environ.copy()
    env["GITHUB_OUTPUT"] = str(output)
    env["EVENT_NAME"] = "workflow_dispatch"
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "ci" / "test_select.py"),
            "--from-env",
            "--map",
            str(REAL),
        ],
        cwd=ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    lines = output.read_text(encoding="utf-8").splitlines()
    assert lines == ["%s=false" % job for job in KNOWN_JOBS]


def test_zero_sha_selects_every_known_job(tmp_path):
    output = tmp_path / "output.txt"
    env = os.environ.copy()
    env["GITHUB_OUTPUT"] = str(output)
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "ci" / "test_select.py"),
            "--base",
            ZERO_SHA,
            "--head",
            "abc",
            "--map",
            str(REAL),
        ],
        cwd=ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    lines = output.read_text(encoding="utf-8").splitlines()
    assert lines == ["%s=true" % job for job in KNOWN_JOBS]


def _map(folder: Path) -> Path:
    path = folder / "map.toml"
    path.write_text(MAP, encoding="utf-8", newline="\n")
    return path


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _git(repo: Path, *args: str) -> None:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or proc.stdout)


def _rev(repo: Path) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()

def test_targets_main_for_pull_request_and_queue_into_main():
    assert targets_main({
        "EVENT_NAME": "pull_request",
        "PR_BASE_REF": "main",
        "PR_HEAD_REF": "release/0.2.2",
    })
    assert targets_main({
        "EVENT_NAME": "pull_request",
        "GITHUB_BASE_REF": "main",
        "GITHUB_HEAD_REF": "card/thing",
    })
    assert targets_main({
        "EVENT_NAME": "pull_request",
        "PR_BASE_REF": "refs/heads/main",
        "PR_HEAD_REF": "refs/heads/release/0.2.2",
    })
    assert not targets_main({
        "EVENT_NAME": "pull_request",
        "PR_BASE_REF": "release/0.2.2",
        "PR_HEAD_REF": "card/thing",
    })
    assert targets_main({"EVENT_NAME": "merge_group", "MQ_BASE_REF": "refs/heads/main"})
    assert targets_main({"EVENT_NAME": "merge_group", "MQ_BASE_REF": "main"})
    assert not targets_main({"EVENT_NAME": "merge_group", "MQ_BASE_REF": "refs/heads/release/0.2.2"})
    assert not targets_main({"EVENT_NAME": "push", "PR_BASE_REF": "main"})
    assert targets_main({
        "EVENT_NAME": "pull_request",
        "PR_BASE_REF": "main",
        "PR_HEAD_REF": "card/thing",
    })


def test_apply_event_jobs_adds_windows_only_into_main():
    into_main = {
        "EVENT_NAME": "pull_request",
        "PR_BASE_REF": "main",
        "PR_HEAD_REF": "card/thing",
    }
    assert apply_event_jobs(set(), into_main) == {"pytest_windows"}
    assert apply_event_jobs({"pytest"}, into_main) == {"pytest", "pytest_windows"}
    card = {
        "EVENT_NAME": "pull_request",
        "PR_BASE_REF": "release/0.2.2",
        "PR_HEAD_REF": "card/thing",
    }
    assert apply_event_jobs({"pytest", "pytest_windows"}, card) == {"pytest"}
    assert apply_event_jobs({"pytest", "pytest_windows"}, {"EVENT_NAME": "merge_group", "MQ_BASE_REF": "refs/heads/release/0.2.2"}) == {"pytest"}
    assert apply_event_jobs({"pytest"}, {"EVENT_NAME": "merge_group", "MQ_BASE_REF": "refs/heads/main"}) == {"pytest", "pytest_windows"}
