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


def test_ls_tree_and_read_blobs_are_cached_inside_a_memo_scope(tmp_path, monkeypatch):
    from rco.core import memo

    repo, sha = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n", "b.py": "y = 2\n"})
    calls = []
    real = gitread._git

    def wrapped(repo_path, *args, stdin=None, env=None):
        calls.append(args[0])
        return real(repo_path, *args, stdin=stdin, env=env)

    monkeypatch.setattr(gitread, "_git", wrapped)

    gitread.ls_tree(repo, sha)
    gitread.ls_tree(repo, sha)
    assert calls.count("ls-tree") == 2  # no scope: every call hits git

    calls.clear()
    with memo.scope():
        first = gitread.ls_tree(repo, sha)
        again = gitread.ls_tree(repo, sha)
        assert first == again and calls.count("ls-tree") == 1
        oid_a = first[0].blob
        oid_b = first[1].blob
        one = gitread.read_blobs(repo, [oid_a])
        two = gitread.read_blobs(repo, [oid_a])
        assert one == two and calls.count("cat-file") == 1
        both = gitread.read_blobs(repo, [oid_a, oid_b])
        assert oid_a in both and oid_b in both
        assert calls.count("cat-file") == 2  # only the missing blob is fetched
    # outside the scope the next call hits git again
    gitread.ls_tree(repo, sha)
    assert calls.count("ls-tree") == 2
