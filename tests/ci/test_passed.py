"""rco tests --record / --passed: never rerun tests on a tree that already passed.

Keyed on the git tree, so it holds for every way a change lands: a merge
queue commit, a merge commit, a squash, a rebase, and the push to the base
branch after any of them. The PR run records the merge commit it tested;
that commit is kept by no branch, so a later run rebuilds its tree from
the two parents in the record.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from rco import cli
from rco.ci import passed
from rco.ci.affected import affected

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@invalid", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@invalid", "GIT_AUTHOR_DATE": "1700000000 +0000",
       "GIT_COMMITTER_DATE": "1700000000 +0000"}


def git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                       text=True, env={**os.environ, **ENV})
    return p.stdout.strip()


def write(repo: Path, files: dict[str, str], msg: str) -> str:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def merge(repo: Path, base: str, head: str) -> str:
    """GitHub's PR merge commit (or a merge-method queue commit): parents base, head."""
    git(repo, "checkout", "-q", "--detach", base)
    git(repo, "merge", "-q", "--no-ff", "-m", "merge", head)
    return git(repo, "rev-parse", "HEAD")


def squash(repo: Path, base: str, head: str) -> str:
    """A squash merge: one commit on base with the merged tree."""
    tree = git(repo, "merge-tree", "--write-tree", base, head).splitlines()[0]
    return git(repo, "commit-tree", tree, "-p", base, "-m", "squash")


def rebase(repo: Path, base: str, commits: list[str]) -> str:
    """A rebase merge: each PR commit replayed onto base."""
    git(repo, "checkout", "-q", "--detach", base)
    for c in commits:
        git(repo, "cherry-pick", "--allow-empty", c)
    return git(repo, "rev-parse", "HEAD")


def setup(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    s = {}
    s["b0"] = write(repo, {
        "app/__init__.py": "",
        "app/a.py": "def a():\n    return 1\n",
        "app/b.py": "def b():\n    return 1\n",
        "tests/test_a.py": "from app.a import a\n\ndef test_a():\n    assert a()\n",
        "tests/test_b.py": "from app.b import b\n\ndef test_b():\n    assert b()\n",
        "README.md": "x\n"}, "base")
    git(repo, "checkout", "-q", "-b", "pr")
    s["h1"] = write(repo, {"app/a.py": "def a():\n    return 2\n"}, "pr 1")
    s["h2"] = write(repo, {"README.md": "x y\n"}, "pr 2")
    git(repo, "checkout", "-q", "main")
    s["b1"] = write(repo, {"app/b.py": "def b():\n    return 2\n"}, "base moved")
    return repo, s


def pr_record(tmp_path: Path, repo: Path, base: str, head: str) -> str:
    """What the PR run records, made in a separate clone: the merge commit it
    tested never reaches the repo the later run sees."""
    ci = tmp_path / "pr-run"
    subprocess.run(["git", "clone", "-q", "--no-local", str(repo), str(ci)], check=True)
    git(ci, "fetch", "-q", "origin", "pr:pr")
    m = merge(ci, base, head)
    rec = passed.record(ci, m)
    assert rec.parents == (base, head)
    return rec.name()


def has_tree(repo: Path, tree: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), "cat-file", "-e", tree + "^{tree}"],
                          capture_output=True).returncode == 0


def pick(repo: Path, base: str, head: str, records: list[str] | None):
    r = affected(repo, base, head, passed=records)
    return r.select, r.tests, (r.passed.mode if r.passed else None)


def test_merge_queue_commit_with_the_tested_tree_skips(tmp_path):
    repo, s = setup(tmp_path)
    rec = pr_record(tmp_path, repo, s["b0"], s["h2"])
    queue = merge(repo, s["b0"], s["h2"])
    assert pick(repo, s["b0"], queue, None)[1] == ("tests/test_a.py",)  # without the record
    assert pick(repo, s["b0"], queue, [rec]) == ("none", (), "skip")


def test_squash_rebase_and_merge_commit_pushes_skip_when_the_base_did_not_move(tmp_path):
    repo, s = setup(tmp_path)
    rec = pr_record(tmp_path, repo, s["b0"], s["h2"])
    landed = {"squash": squash(repo, s["b0"], s["h2"]),
              "rebase": rebase(repo, s["b0"], [s["h1"], s["h2"]]),
              "merge commit": merge(repo, s["b0"], s["h2"])}
    for how, sha in landed.items():
        # the push run after the merge: BASE is the push's before sha
        assert pick(repo, s["b0"], sha, [rec]) == ("none", (), "skip"), how


def test_base_moved_selects_only_what_changed_since_the_tested_tree(tmp_path):
    repo, s = setup(tmp_path)
    rec = pr_record(tmp_path, repo, s["b0"], s["h2"])
    landed = {"squash": squash(repo, s["b1"], s["h2"]),
              "rebase": rebase(repo, s["b1"], [s["h1"], s["h2"]]),
              "merge commit or queue": merge(repo, s["b1"], s["h2"])}
    for how, sha in landed.items():
        # the PR's own change (app/a.py) already passed; only the base move is new
        assert pick(repo, s["b1"], sha, [rec]) == (
            "tests", ("tests/test_b.py",), "incremental"), how
        assert pick(repo, s["b1"], sha, None)[1] == ("tests/test_a.py",), how


def test_a_tested_merge_tree_no_branch_keeps_is_rebuilt_from_its_parents(tmp_path):
    repo, s = setup(tmp_path)
    rec = pr_record(tmp_path, repo, s["b1"], s["h2"])  # the PR run tested b1 + PR
    assert not has_tree(repo, passed.parse(rec).tree)
    git(repo, "checkout", "-q", "main")
    b2 = write(repo, {"app/b.py": "def b():\n    return 3\n"}, "base moved again")
    for how, sha in {"squash": squash(repo, b2, s["h2"]),
                     "merge commit or queue": merge(repo, b2, s["h2"])}.items():
        assert pick(repo, b2, sha, [rec]) == ("tests", ("tests/test_b.py",), "incremental"), how
    same = merge(repo, s["b1"], s["h2"])  # what the queue builds when the base did not move
    assert pick(repo, s["b1"], same, [rec]) == ("none", (), "skip")


def test_nearest_green_tree_wins(tmp_path):
    repo, s = setup(tmp_path)
    old = pr_record(tmp_path, repo, s["b0"], s["h2"])
    on_b1 = passed.record(repo, s["b1"]).name()  # the base's own push run passed
    sha = squash(repo, s["b1"], s["h2"])
    sel, tests, mode = pick(repo, s["b1"], sha, [on_b1, old])
    assert mode == "incremental" and tests == ("tests/test_b.py",)


def test_unknown_or_unusable_records_fall_back_to_the_usual_range(tmp_path):
    repo, s = setup(tmp_path)
    sha = squash(repo, s["b1"], s["h2"])
    usual = pick(repo, s["b1"], sha, None)[:2]
    missing = "rco-passed-" + "0" * 40  # a tree this repo has never seen, no parents
    wrong = "-".join(("rco-passed-" + "1" * 40, s["b0"], s["h2"]))  # parents rebuild another tree
    for records in ([], ["garbage"], [missing], [wrong]):
        sel, tests, mode = pick(repo, s["b1"], sha, records)
        assert (sel, tests) == usual and mode == "full", records


def test_record_and_passed_on_the_command_line(tmp_path, capsys):
    repo, s = setup(tmp_path)
    m = merge(repo, s["b0"], s["h2"])
    assert cli.main(["tests", m, "--record", "--format", "markdown", "--repo", str(repo)]) == 0
    rec = capsys.readouterr().out.strip()
    assert rec == "-".join(("rco-passed-" + git(repo, "rev-parse", m + "^{tree}"),
                            s["b0"], s["h2"]))
    queue = merge(repo, s["b0"], s["h2"])
    assert cli.main(["tests", s["b0"], queue, "--passed", rec, "--repo", str(repo)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["select"] == "none" and out["changed"] == []
    assert out["passed"]["mode"] == "skip"
    assert cli.main(["tests", s["b0"], queue, "--passed", rec, "--list",
                     "--repo", str(repo)]) == 0
    assert capsys.readouterr().out.strip() == ""


def test_init_ci_tests_writes_the_workflow_that_records_and_reuses_green_trees(tmp_path):
    repo, _ = setup(tmp_path)
    assert cli.main(["init", "--no-config", "--no-ci", "--repo", str(repo)]) == 0
    wf = repo / ".github" / "workflows" / "rco-tests.yml"
    assert not wf.exists()  # opt-in
    assert cli.main(["init", "--ci-tests", "--no-config", "--no-ci", "--repo", str(repo)]) == 0
    text = wf.read_text(encoding="utf-8")
    for want in ("merge_group:", "pull_request:", "actions: read", '--passed "$r"',
                 "rco tests --record --format markdown", "startswith(\"rco-passed-\")",
                 "repos/$GITHUB_REPOSITORY/commits/$GITHUB_SHA/pulls"):
        assert want in text, want
    # the record step runs last, after the tests passed
    assert text.index("Record the tree that passed") > text.index("python -m pytest $selected")
