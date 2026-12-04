"""Card 1396: `rco baseline` returns JSON per commit over only the committed files."""
import json
import subprocess
from shutil import which

import pytest

from rco import __version__, cli
from rco.core import fixture
from rco.core.output import Exit, UsageError
from rco.measure import baseline, metrics
from rco.measure.baseline import SCHEMA

CORE = ("def add(x: int, y: int) -> int:\n"
        "    return x + y\n")
CORE2 = ("def add(x: int, y: int) -> int:\n"
         "    return x + y + 7919\n")
CORE_MARK = "7919"
APP = ("from pkg.core import add\n\n"
       "def main() -> int:\n"
       "    return add(1, 2)\n")
APP2 = ("from pkg.core import add\n\n"
        "def main() -> int:\n"
        "    return add(1, 2) + 3\n")


def _repo(tmp_path):
    repo, a = fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "",
        "pkg/core.py": CORE,
        "app.py": APP,
    })
    b = fixture.commit(repo, {"pkg/core.py": CORE2}, "edit core")
    c = fixture.commit(repo, {"app.py": APP2}, "edit app")
    return repo, a, b, c


def _count():
    return metrics.counter()


def test_json_per_commit_only_changed_files_not_the_full_file(tmp_path, capsys):
    repo, a, b, c = _repo(tmp_path)
    assert cli.main(["baseline", "--repo", str(repo), "--last", "2"]) == Exit.OK
    doc = json.loads(capsys.readouterr().out)
    assert doc["schema"] == SCHEMA and doc["method"] == "rco"
    assert doc["rco_version"] == __version__
    by = {row["sha"]: row for row in doc["commits"]}
    assert set(by) == {b, c}
    assert doc["summary"]["n"] == 2
    name, count = _count()
    # rco tokens are the outlined parts of the changed file, not the file text
    # and not the imported neighbor (app.py imports pkg/core.py).
    from rco.measure.baseline import _parts_text
    for sha, parent, path, full in (
        (b, a, "pkg/core.py", CORE2),
        (c, b, "app.py", APP2),
    ):
        row = by[sha]
        assert row["sha"] == sha and row["files"] == 1
        parts = _parts_text(repo, sha, parent, [path])
        want = count(parts)
        assert row["tokens"] == want
        assert row["tokens"] != count(full)
        # the outline is of the changed file only: a body mark in the
        # imported neighbor is not in the app.py commit parts
        if path == "app.py":
            assert CORE_MARK not in parts


def test_grep_uses_the_same_commits_and_shape(tmp_path, capsys, monkeypatch):
    repo, a, b, c = _repo(tmp_path)
    # CI images may lack ctags; the shape test stubs the grep+ctags text
    monkeypatch.setattr(baseline, "_grep_text", lambda repo, sha, changed: "tag main\n")
    assert cli.main(["baseline", "--repo", str(repo), "--last", "2"]) == Exit.OK
    rco = json.loads(capsys.readouterr().out)
    assert cli.main(["baseline", "--repo", str(repo), "--last", "2", "--grep"]) == Exit.OK
    grep = json.loads(capsys.readouterr().out)
    assert grep["schema"] == rco["schema"] == SCHEMA
    assert set(grep.keys()) == set(rco.keys())
    assert grep["method"] == "grep" and rco["method"] == "rco"
    assert [row["sha"] for row in grep["commits"]] == [row["sha"] for row in rco["commits"]]
    for left, right in zip(grep["commits"], rco["commits"]):
        assert set(left) == set(right) == {"sha", "files", "tokens"}
        assert left["sha"] == right["sha"] and left["files"] == right["files"]
        assert isinstance(left["tokens"], int)
    assert set(grep["summary"]) == set(rco["summary"])
    # a with-versus-without story is not printed
    assert "without" not in json.dumps(grep) and "saved_pct" not in json.dumps(rco)


def test_grep_is_usage_when_ctags_is_missing(tmp_path, capsys, monkeypatch):
    repo, *_ = _repo(tmp_path)
    def _missing():
        raise UsageError(baseline.INSTALL_CTAGS)
    monkeypatch.setattr(baseline, "_ctags_bin", _missing)
    assert cli.main(["baseline", "--repo", str(repo), "--last", "1", "--grep"]) == Exit.USAGE
    assert "ctags" in capsys.readouterr().err


def _universal_ctags() -> bool:
    """True when the ctags on PATH is universal-ctags, the tool --grep documents.
    The Windows runner's ctags is Strawberry Perl's older build, which cannot make its temp file."""
    path = which("ctags")
    if not path:
        return False
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "Universal Ctags" in out


def test_grep_runs_ctags_when_installed(tmp_path, capsys):
    if not _universal_ctags():
        pytest.skip("needs universal-ctags; the ctags on PATH is missing or another build")
    repo, *_ = _repo(tmp_path)
    assert cli.main(["baseline", "--repo", str(repo), "--last", "1", "--grep"]) == Exit.OK
    doc = json.loads(capsys.readouterr().out)
    assert doc["method"] == "grep" and doc["commits"][0]["tokens"] >= 0


def test_default_is_json_and_replay_is_gone(tmp_path, capsys):
    repo, *_ = _repo(tmp_path)
    assert cli.main(["baseline", "--repo", str(repo)]) == Exit.OK
    doc = json.loads(capsys.readouterr().out)
    assert doc["schema"] == SCHEMA and len(doc["commits"]) >= 1
    assert cli.main(["replay", "--repo", str(repo)]) == Exit.USAGE
    err = capsys.readouterr().err
    assert "invalid choice" in err and "replay" in err


def test_metrics_and_every_subcommand_are_usage_errors(tmp_path, capsys):
    repo, base, *_ = _repo(tmp_path)
    head = fixture.git(repo, "rev-parse", "HEAD").strip()
    cases = (
        ["metrics"],
        ["metrics", "measure", "--repo", str(repo), "--base", base, "--head", head, "--pr", "1"],
        ["metrics", "summary", str(tmp_path)],
        ["metrics", "bypass", "--repo", str(repo)],
        ["metrics", "check", str(tmp_path / "rco-metrics.json")],
    )
    for argv in cases:
        assert cli.main(argv) == Exit.USAGE, argv
        err = capsys.readouterr().err
        assert "invalid choice" in err and "metrics" in err, (argv, err)


def test_pr_uses_base_head_commits_and_check_accepts_the_file(tmp_path, capsys, monkeypatch):
    repo, a, b, c = _repo(tmp_path)
    monkeypatch.setenv("PR_NUMBER", "42")
    monkeypatch.setenv("PR_BASE", a)
    monkeypatch.setenv("PR_HEAD", c)
    out = tmp_path / "rco-metrics.json"
    assert cli.main(["baseline", "--repo", str(repo), "--pr", "42",
                     "--out", str(out)]) == Exit.OK
    capsys.readouterr()
    doc = json.loads(out.read_text())
    assert doc["pr"] == 42
    assert doc["base_sha"] == a and doc["head_sha"] == c
    assert {row["sha"] for row in doc["commits"]} == {b, c}
    assert metrics.check(doc) == []


def test_pr_cannot_combine_with_last_or_since(tmp_path, capsys):
    repo, *_ = _repo(tmp_path)
    assert cli.main(["baseline", "--repo", str(repo), "--pr", "1",
                     "--last", "2"]) == Exit.USAGE
    err = capsys.readouterr().err
    assert "--pr" in err


def test_markdown_has_no_with_versus_without_story(tmp_path, capsys):
    repo, *_, c = _repo(tmp_path)
    assert cli.main(["baseline", "--repo", str(repo), "--last", "1",
                     "--format", "markdown"]) == Exit.OK
    text = capsys.readouterr().out
    assert text.startswith("# rco baseline")
    assert c in text  # every number is labelled with the sha
    assert "without rco" not in text and "saved" not in text.lower()


def test_since_and_skip_rules_match_between_methods(tmp_path, capsys):
    repo, a, b, c = _repo(tmp_path)
    # a date after all commits yields a usage error for both methods
    assert cli.main(["baseline", "--repo", str(repo),
                     "--since", "2099-01-01"]) == Exit.USAGE
    capsys.readouterr()
    assert cli.main(["baseline", "--repo", str(repo),
                     "--since", "2099-01-01", "--grep"]) == Exit.USAGE
    # --max-files 0 is refused the same way
    assert cli.main(["baseline", "--repo", str(repo), "--max-files", "0"]) == Exit.USAGE
