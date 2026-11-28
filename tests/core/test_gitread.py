"""Reading a commit from git (rco.core.gitread)."""
import pytest

from rco.core import fixture, gitread
from rco.core.output import UsageError


def test_ls_tree_and_read_blobs_see_the_commit_not_the_worktree(tmp_path):
    repo, sha = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n", "d/b.txt": "b\n"})
    (repo / "a.py").write_text("x = 2\n")
    entries = {e.path: e for e in gitread.ls_tree(repo, sha)}
    assert sorted(entries) == ["a.py", "d/b.txt"]
    blobs = gitread.read_blobs(repo, [entries["a.py"].blob])
    assert blobs[entries["a.py"].blob] == b"x = 1\n"
    assert gitread.resolve(repo, "HEAD") == sha and gitread.has_commit(repo, sha)
    assert gitread.worktree_differs(repo, sha) == ("a.py",)


def test_a_bad_rev_is_a_usage_error(tmp_path):
    repo, _ = fixture.make_repo(tmp_path / "r", {"a.py": "\n"})
    with pytest.raises(UsageError):
        gitread.resolve(repo, "no-such-rev")
