"""Scratch git repos (rco.core.fixture): fixed identity and date, so SHAs repeat."""
from rco.core import fixture, gitread


def test_the_same_files_give_the_same_sha(tmp_path):
    files = {"a.py": "x = 1\n", "b/c.txt": b"\x00bytes"}
    _, one = fixture.make_repo(tmp_path / "one", files)
    _, two = fixture.make_repo(tmp_path / "two", files)
    assert one == two


def test_commit_adds_on_top_and_the_drift_repo_is_a_git_repo(tmp_path):
    repo, first = fixture.make_repo(tmp_path / "r", {"a.py": "\n"})
    second = fixture.commit(repo, {"b.py": "\n"})
    assert second != first and fixture.git(repo, "rev-parse", "HEAD^").strip() == first
    with fixture.drift_repo() as (drift, sha):
        assert gitread.has_commit(drift, sha)
