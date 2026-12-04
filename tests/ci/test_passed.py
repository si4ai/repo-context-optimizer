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
import shutil
import subprocess
from pathlib import Path

import pytest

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
                            s["b0"], s["h2"], "env" + passed.detect(repo, m).tag))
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


def test_a_selected_test_file_no_node_reached_still_runs_whole(tmp_path, capsys):
    # a class attribute or a module-level pytestmark: no test function changed,
    # but the file must run, so --list never comes back empty for select "tests"
    repo, s = setup(tmp_path)
    git(repo, "checkout", "-q", "main")
    cls = "from app.b import b\n\nclass TestB:\n    K = {}\n\n    def test_b(self):\n        assert b() == self.K\n"
    c0 = write(repo, {"tests/test_b.py": cls.format(2)}, "class")
    c1 = write(repo, {"tests/test_b.py": cls.format(0)}, "attribute")
    c2 = write(repo, {"tests/test_b.py": "import pytest\npytestmark = pytest.mark.skip\n"
                      + cls.format(0)}, "pytestmark")
    # select_nodes maps each itself (card 1421): the class runs as one node, the
    # pytestmark runs the file whole with its reason; the _cover_tests net is not needed
    want = {(c0, c1): ("tests/test_b.py::TestB", None),
            (c1, c2): ("tests/test_b.py", "its module-level pytestmark changed, which marks every test in it")}
    for (base, head), (node, why) in want.items():
        r = affected(repo, base, head)
        assert r.select == "tests" and r.tests == ("tests/test_b.py",)
        assert r.nodes == (node,) and dict(r.whole).get("tests/test_b.py") == why
        assert cli.main(["tests", base, head, "--list", "--repo", str(repo)]) == 0
        assert capsys.readouterr().out.split() == [node]


def run_selection_step(tmp_path: Path, repo: Path, rco_json: dict | None, base: str, head: str) -> list[str] | None:
    """Run the "Run the tests rco tests selects" step of the generated workflow, with
    a pytest that only records its arguments. rco_json stands in for `rco tests`
    (None: the real rco). Returns pytest's argv, or None when pytest never ran."""
    import sys
    from rco.init import tests_workflow_text
    from tests.test_init import _yaml_module
    data = _yaml_module().safe_load(tests_workflow_text("main"))
    steps = [st for job in data["jobs"].values() for st in job.get("steps", [])]
    script = next(st["run"] for st in steps if st.get("name") == "Run the tests rco tests selects")
    box = tmp_path / "step"
    (box / "bin").mkdir(parents=True)
    src = str(Path(__file__).resolve().parents[2] / "src")
    if rco_json is None:
        (box / "bin" / "rco").write_text(f"#!/bin/sh\nPYTHONPATH={src} exec {sys.executable} -m rco \"$@\"\n",
                                         encoding="utf-8")
    else:
        (box / "fixture.json").write_text(json.dumps(
            {"base": base, "head": head, "reasons": [], "nodes": [], "tests": [], **rco_json}),
            encoding="utf-8")
        (box / "bin" / "rco").write_text(f"#!/bin/sh\ncat {box / 'fixture.json'}\n", encoding="utf-8")
    (box / "bin" / "rco").chmod(0o755)
    (box / "bin" / "python").symlink_to(sys.executable)
    (box / "fake").mkdir()
    (box / "fake" / "pytest.py").write_text(
        "import json, sys\nopen(%r, 'w').write(json.dumps(sys.argv[1:]))\n" % str(box / "argv.json"),
        encoding="utf-8")
    git(repo, "checkout", "-q", "--detach", head)
    env = {**os.environ, "PATH": f"{box / 'bin'}{os.pathsep}{os.environ['PATH']}",
           "PYTHONPATH": str(box / "fake"), "RUNNER_TEMP": str(box), "GITHUB_STEP_SUMMARY": str(box / "sum.md"),
           "GITHUB_OUTPUT": str(box / "out.txt"), "EVENT_NAME": "pull_request", "PUSH_BEFORE": "",
           "MQ_BASE": "", "RECORDS": ""}
    # the step takes HEAD^1 as the base, so run it on a commit whose parent is `base`
    subprocess.run(["bash", "-c", script], cwd=repo, env=env, check=True, capture_output=True)
    argv = box / "argv.json"
    return json.loads(argv.read_text(encoding="utf-8")) if argv.exists() else None


def test_generated_workflow_never_skips_a_selection_with_no_test_node(tmp_path):
    """Card 1419: an empty node list is "no tests" only when rco says select none."""
    repo, s = setup(tmp_path)
    git(repo, "checkout", "-q", "main")
    cls = "from app.b import b\n\nclass TestB:\n    K = {}\n\n    def test_b(self):\n        assert b() == self.K\n"
    c0 = write(repo, {"tests/test_b.py": cls.format(2)}, "class")
    c1 = write(repo, {"tests/test_b.py": cls.format(0)}, "attribute")
    runs = iter(range(100))

    def run(report):
        return run_selection_step(tmp_path / str(next(runs)), repo, report, c0, c1)

    # rco reporting select tests with nodes: those nodes
    assert run({"select": "tests", "tests": ["tests/test_b.py"], "nodes": ["tests/test_b.py::TestB::test_b"]}) \
        == ["tests/test_b.py::TestB::test_b"]
    # select tests but no node: the files run (this ran nothing and recorded the tree green)
    assert run({"select": "tests", "tests": ["tests/test_b.py"], "nodes": []}) == ["tests/test_b.py"]
    # select all or tests with neither list: the whole suite
    assert run({"select": "all", "tests": [], "nodes": []}) == []
    assert run({"select": "tests", "tests": [], "nodes": [], "reasons": ["x"]}) == []
    # only select none runs nothing
    assert run({"select": "none", "tests": [], "nodes": []}) is None


def test_generated_workflow_runs_the_failing_file_for_a_class_attribute_change(tmp_path):
    """Card 1419's repro with the real rco: K=2 to K=0 in a test class.

    Since card 1421 a class-body change selects that class's node id, so pytest is
    given `tests/test_b.py::TestB` (it runs the class's tests, the failing ones), not
    the whole file. What matters is that something runs: the old workflow ran nothing."""
    repo, s = setup(tmp_path)
    git(repo, "checkout", "-q", "main")
    cls = "from app.b import b\n\nclass TestB:\n    K = {}\n\n    def test_b(self):\n        assert b() == self.K\n"
    c0 = write(repo, {"tests/test_b.py": cls.format(2)}, "class")
    c1 = write(repo, {"tests/test_b.py": cls.format(0)}, "attribute")
    assert run_selection_step(tmp_path, repo, None, c0, c1) == ["tests/test_b.py::TestB"]


def run_selection_step(tmp_path: Path, repo: Path, rco_json: dict | None, base: str, head: str) -> list[str] | None:
    """Run the "Run the tests rco tests selects" step of the generated workflow, with
    a pytest that only records its arguments. rco_json stands in for `rco tests`
    (None: the real rco). Returns pytest's argv, or None when pytest never ran."""
    import sys
    from rco.init import tests_workflow_text
    from tests.test_init import _yaml_module
    data = _yaml_module().safe_load(tests_workflow_text("main"))
    steps = [st for job in data["jobs"].values() for st in job.get("steps", [])]
    script = next(st["run"] for st in steps if st.get("name") == "Run the tests rco tests selects")
    box = tmp_path / "step"
    (box / "bin").mkdir(parents=True)
    src = str(Path(__file__).resolve().parents[2] / "src")
    if rco_json is None:
        (box / "bin" / "rco").write_text(f"#!/bin/sh\nPYTHONPATH={src} exec {sys.executable} -m rco \"$@\"\n",
                                         encoding="utf-8")
    else:
        (box / "fixture.json").write_text(json.dumps(
            {"base": base, "head": head, "reasons": [], "nodes": [], "tests": [], **rco_json}),
            encoding="utf-8")
        (box / "bin" / "rco").write_text(f"#!/bin/sh\ncat {box / 'fixture.json'}\n", encoding="utf-8")
    (box / "bin" / "rco").chmod(0o755)
    (box / "bin" / "python").symlink_to(sys.executable)
    (box / "fake").mkdir()
    (box / "fake" / "pytest.py").write_text(
        "import json, sys\nopen(%r, 'w').write(json.dumps(sys.argv[1:]))\n" % str(box / "argv.json"),
        encoding="utf-8")
    git(repo, "checkout", "-q", "--detach", head)
    env = {**os.environ, "PATH": f"{box / 'bin'}{os.pathsep}{os.environ['PATH']}",
           "PYTHONPATH": str(box / "fake"), "RUNNER_TEMP": str(box), "GITHUB_STEP_SUMMARY": str(box / "sum.md"),
           "GITHUB_OUTPUT": str(box / "out.txt"), "EVENT_NAME": "pull_request", "PUSH_BEFORE": "",
           "MQ_BASE": "", "RECORDS": ""}
    # the step takes HEAD^1 as the base, so run it on a commit whose parent is `base`
    subprocess.run(["bash", "-c", script], cwd=repo, env=env, check=True, capture_output=True)
    argv = box / "argv.json"
    return json.loads(argv.read_text(encoding="utf-8")) if argv.exists() else None


def test_generated_workflow_never_skips_a_selection_with_no_test_node(tmp_path):
    """Card 1419: an empty node list is "no tests" only when rco says select none."""
    repo, s = setup(tmp_path)
    git(repo, "checkout", "-q", "main")
    cls = "from app.b import b\n\nclass TestB:\n    K = {}\n\n    def test_b(self):\n        assert b() == self.K\n"
    c0 = write(repo, {"tests/test_b.py": cls.format(2)}, "class")
    c1 = write(repo, {"tests/test_b.py": cls.format(0)}, "attribute")
    runs = iter(range(100))

    def run(report):
        return run_selection_step(tmp_path / str(next(runs)), repo, report, c0, c1)

    # rco reporting select tests with nodes: those nodes
    assert run({"select": "tests", "tests": ["tests/test_b.py"], "nodes": ["tests/test_b.py::TestB::test_b"]}) \
        == ["tests/test_b.py::TestB::test_b"]
    # select tests but no node: the files run (this ran nothing and recorded the tree green)
    assert run({"select": "tests", "tests": ["tests/test_b.py"], "nodes": []}) == ["tests/test_b.py"]
    # select all or tests with neither list: the whole suite
    assert run({"select": "all", "tests": [], "nodes": []}) == []
    assert run({"select": "tests", "tests": [], "nodes": [], "reasons": ["x"]}) == []
    # only select none runs nothing
    assert run({"select": "none", "tests": [], "nodes": []}) is None


def test_generated_workflow_runs_the_failing_file_for_a_class_attribute_change(tmp_path):
    """Card 1419's repro with the real rco: K=2 to K=0 in a test class."""
    repo, s = setup(tmp_path)
    git(repo, "checkout", "-q", "main")
    cls = "from app.b import b\n\nclass TestB:\n    K = {}\n\n    def test_b(self):\n        assert b() == self.K\n"
    c0 = write(repo, {"tests/test_b.py": cls.format(2)}, "class")
    c1 = write(repo, {"tests/test_b.py": cls.format(0)}, "attribute")
    assert run_selection_step(tmp_path, repo, None, c0, c1) == ["tests/test_b.py"]


GH_STUB = """#!/usr/bin/env python3
import json, os, subprocess, sys
url = sys.argv[2]
with open(os.environ["GH_LOG"], "a") as f:
    f.write(url + "\\n")
data = json.load(open(os.environ["GH_FIXTURES"])).get(url)
if data is None:
    sys.exit(1)
expr = sys.argv[sys.argv.index("--jq") + 1]
sys.stdout.write(subprocess.run(["jq", "-r", expr], input=json.dumps(data),
                                capture_output=True, text=True, check=True).stdout)
"""


def lookup_script(workflow: str) -> str:
    """The run block of the "Find trees already tested green" step, parsed as YAML."""
    from tests.test_init import _yaml_module
    data = _yaml_module().safe_load(workflow)
    steps = [st for job in data["jobs"].values() for st in job.get("steps", [])]
    return next(st["run"] for st in steps if st.get("name") == "Find trees already tested green")


def run_lookup(tmp_path: Path, repo: Path, script: str, workflow_file: str, queue: str,
               pr_head: str, rec: str) -> tuple[list[str], list[str]]:
    """Run the lookup as a merge_group run with a real head_ref shape and a stub gh."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "gh").write_text(GH_STUB, encoding="utf-8")
    (bin_dir / "gh").chmod(0o755)
    r = "o/r"
    fixtures = {
        f"repos/{r}/pulls/190": {"head": {"sha": pr_head}},
        f"repos/{r}/actions/workflows/{workflow_file}/runs?head_sha={pr_head}"
        "&status=success&per_page=5": {"workflow_runs": [{"id": 7}]},
        f"repos/{r}/actions/runs/7/artifacts": {"artifacts": [
            {"name": rec, "expired": False},
            {"name": "rco-passed-" + "2" * 40, "expired": True},
            {"name": "coverage", "expired": False}]},
    }
    (tmp_path / "fx.json").write_text(json.dumps(fixtures), encoding="utf-8")
    out, log = tmp_path / "out.txt", tmp_path / "gh.log"
    for f in (out, log):
        f.write_text("", encoding="utf-8")
    git(repo, "checkout", "-q", "--detach", queue)
    base = git(repo, "rev-parse", queue + "^1")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
           "GH_LOG": str(log), "GH_FIXTURES": str(tmp_path / "fx.json"), "GH_TOKEN": "x",
           "GITHUB_OUTPUT": str(out), "GITHUB_REPOSITORY": r, "GITHUB_SHA": queue,
           "EVENT_NAME": "merge_group", "PR_HEAD": "",
           # GitHub's merge_group.head_ref: the suffix is the queue BASE, not the PR head
           "MQ_HEAD_REF": f"refs/heads/gh-readonly-queue/main/pr-190-{base}"}
    subprocess.run(["bash", "-c", script], cwd=repo, env=env, check=True, capture_output=True)
    records = out.read_text(encoding="utf-8").split("records=", 1)[1].split()
    return records, log.read_text(encoding="utf-8").split()


def test_queue_lookup_reads_the_pr_heads_record_in_both_workflows(tmp_path):
    if shutil.which("jq") is None:
        pytest.skip("needs jq")
    repo, s = setup(tmp_path)
    rec = pr_record(tmp_path, repo, s["b0"], s["h2"])
    root = Path(__file__).resolve().parents[2]
    from rco.init import tests_workflow_text
    flows = {"rco-tests.yml": tests_workflow_text("main"),
             "ci.yml": (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")}
    for name, text in flows.items():
        assert "pull-requests: read" in text, name
        script = lookup_script(text)
        # a merge-method queue commit (PR head is HEAD^2) and a squash-method one
        # (single parent: only the PR number in head_ref finds the PR head)
        for how, queue in {"merge": merge(repo, s["b0"], s["h2"]),
                           "squash": squash(repo, s["b0"], s["h2"])}.items():
            records, calls = run_lookup(tmp_path, repo, script, name, queue, s["h2"], rec)
            assert records == [rec], (name, how)
            assert "repos/o/r/pulls/190" in calls, (name, how)
            assert pick(repo, s["b0"], queue, records) == ("none", (), "skip"), (name, how)


def test_generated_workflow_parses_and_records_after_the_tests(tmp_path):
    from rco.init import tests_workflow_text
    from tests.test_init import _yaml_module
    data = _yaml_module().safe_load(tests_workflow_text("main"))
    assert set(data["on"]) == {"pull_request", "merge_group", "push"}
    assert data["permissions"] == {"contents": "read", "actions": "read",
                                   "pull-requests": "read"}
    names = [st.get("name", st.get("uses", "")) for st in data["jobs"]["tests"]["steps"]]
    assert names.index("Record the tree that passed") > names.index("Run the tests rco tests selects")


def test_run_selected_tests_passes_rco_passed_to_rco_tests(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root))
    from ci.run_selected_tests import load_report, rco_env
    repo, s = setup(tmp_path)
    # the record's run and the selection see one PYTHONPATH (it is in the digest)
    monkeypatch.setenv("PYTHONPATH", str(root / "src"))
    monkeypatch.setenv("PYTHONPATH", rco_env(repo)["PYTHONPATH"])
    rec = pr_record(tmp_path, repo, s["b0"], s["h2"])
    queue = merge(repo, s["b0"], s["h2"])
    monkeypatch.setenv("RCO_PASSED", f" {rec}  garbage ")
    data, err = load_report(s["b0"], queue, repo)
    assert err == "" and data["passed"]["mode"] == "skip" and data["select"] == "none"
    assert data["passed"]["records"] == 2
    monkeypatch.setenv("RCO_PASSED", "")
    data, _ = load_report(s["b0"], queue, repo)
    assert "passed" not in data and data["tests"] == ["tests/test_a.py"]


def test_run_selected_tests_records_with_the_selections_pythonpath(tmp_path, monkeypatch, capfd):
    """ci.yml records with `run_selected_tests.py --record`: the record's digest
    is the one the next job's selection computes, so it can skip."""
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root))
    from ci.run_selected_tests import load_report, main, rco_env
    repo, s = setup(tmp_path)
    monkeypatch.setenv("PYTHONPATH", str(root / "src"))
    git(repo, "checkout", "-q", s["h2"])
    assert main(["--record", "--repo", str(repo)]) == 0
    rec = capfd.readouterr().out.strip()
    assert rec.startswith("rco-passed-") and not rec.endswith("envnone")
    monkeypatch.setenv("PYTHONPATH", rco_env(repo)["PYTHONPATH"])  # src already first: kept once
    assert rco_env(repo)["PYTHONPATH"] == os.environ["PYTHONPATH"]
    monkeypatch.setenv("RCO_PASSED", rec)
    data, err = load_report(s["h2"], s["h2"], repo)
    assert err == "" and data["passed"]["mode"] == "skip", data.get("passed")


def test_passed_and_record_refuse_snapshots(tmp_path, capsys):
    repo, s = setup(tmp_path)
    rec = passed.record(repo, s["h2"]).name()
    for args in (["--passed", rec, "--staged"], ["--passed", rec, "--worktree"],
                 ["--record", "--staged"], ["--record", "--passed", rec]):
        assert cli.main(["tests", *args, "--repo", str(repo)]) != 0, args
    capsys.readouterr()


def test_a_record_tree_in_the_repo_is_used_without_parents(tmp_path):
    # the in-repo branch of _usable_tree: no parents to rebuild from, the tree is there
    repo, s = setup(tmp_path)
    tree = git(repo, "rev-parse", s["b0"] + "^{tree}")
    sha = squash(repo, s["b1"], s["h2"])
    tag = passed.detect(repo, sha).tag
    assert pick(repo, s["b1"], sha, [f"rco-passed-{tree}-env{tag}"])[2] == "incremental"


def test_parse_takes_only_full_lowercase_shas_and_at_most_two_parents():
    t, p = "a" * 40, "b" * 40
    assert passed.parse(f"rco-passed-{t}") == passed.Record(t)
    assert passed.parse(f"rco-passed-{t}-{p}-{p}") == passed.Record(t, (p, p))
    assert passed.parse("rco-passed-" + "c" * 64) == passed.Record("c" * 64)
    e = "0123456789abcdef"
    assert passed.parse(f"rco-passed-{t}-{p}-env{e}") == passed.Record(t, (p,), e)
    assert passed.parse(f"rco-passed-{t}-envnone") == passed.Record(t, (), "none")
    assert passed.Record(t, (p, p), e).name() == f"rco-passed-{t}-{p}-{p}-env{e}"
    for bad in (f"rco-passed-{t}-{p}-{p}-{p}",  # three parents: octopus
                "rco-passed-" + "A" * 40, "rco-passed-" + "a" * 39, "rco-passed-" + "a" * 41,
                "rco-passed-" + "g" * 40, f"rco-passed-{t}x", f"rco-passed-x{t}",
                f"rco-passed-{t}--{p}", "rco-passed-", "",
                f"rco-passed-{t}-env{e[:-1]}", f"rco-passed-{t}-envNONE", f"rco-passed-env{e}"):
        assert passed.parse(bad) is None, bad


def test_an_octopus_merge_records_its_tree_without_parents(tmp_path):
    repo, s = setup(tmp_path)
    git(repo, "checkout", "-q", "-b", "third", s["b0"])
    c = write(repo, {"app/c.py": "def c():\n    return 1\n"}, "third")
    git(repo, "checkout", "-q", "--detach", s["b1"])
    git(repo, "merge", "-q", "--no-ff", "-m", "octopus", s["h2"], c)
    rec = passed.record(repo, "HEAD")
    assert rec.parents == () and passed.parse(rec.name()) == rec
