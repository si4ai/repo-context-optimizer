"""rco.commands.common: the repo, a commit that may not exist yet, the --for warning, the event."""
import argparse

from rco.commands import common
from rco.core import fixture


def test_resolve_sha_is_none_only_for_head_of_an_empty_repo(tmp_path, repo):
    root, base, head = repo
    empty = tmp_path / "empty"
    empty.mkdir()
    fixture.git(empty, "init", "-q")
    assert common.resolve_sha(empty, "HEAD") is None
    assert common.resolve_sha(root, "HEAD") == head
    assert common.resolve_sha(root, base) == base


def test_warn_unmatched_for_names_only_the_missed_paths(repo, capsys):
    root, _, head = repo
    common.warn_unmatched_for(root, head, ["pkg/a.py", "nope/x.py"])
    err = capsys.readouterr().err
    assert "nope/x.py" in err and "pkg/a.py" not in err
    common.warn_unmatched_for(root, head, ["pkg/a.py"])
    assert capsys.readouterr().err == ""


def test_an_event_is_taken_once():
    common.set_event({"pack_tokens": 1})
    assert common.take_event() == {"pack_tokens": 1}
    assert common.take_event() is None


def test_repo_of_reads_the_repo_flag(tmp_path):
    assert common.repo_of(argparse.Namespace(repo=str(tmp_path))) == tmp_path
