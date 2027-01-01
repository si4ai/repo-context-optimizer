"""Card 1574: a run reads each blob from git at most once, and a warm facts store
stops the reads whose facts it holds."""
from __future__ import annotations

import collections

import pytest

from rco import cli
from rco.core import fixture, gitread

FILES = {
    "pyproject.toml": '[project]\nname = "pkg"\n',
    "pkg/__init__.py": "",
    "pkg/core.py": "def add(a, b):\n    return a + b\n\n\nclass Box:\n    def get(self):\n        return 1\n",
    "pkg/use.py": "from pkg.core import add\n\n\ndef twice(x):\n    return add(x, x)\n",
    "tests/test_core.py": "from pkg.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    "README.md": "# pkg\n\nSee [core](pkg/core.py) and `--flag`.\n",
}


@pytest.fixture
def repo(tmp_path):
    root, base = fixture.make_repo(tmp_path / "r", FILES)
    fixture.git(root, "switch", "-q", "-c", "topic")
    fixture.commit(root, {"pkg/core.py": FILES["pkg/core.py"].replace("a + b", "b + a"),
                          "pkg/use.py": FILES["pkg/use.py"] + "\n\ndef thrice(x):\n    return add(x, twice(x))\n"})
    fixture.git(root, "switch", "-q", "-c", "other", base)
    fixture.commit(root, {"pkg/use.py": FILES["pkg/use.py"].replace("x, x", "x, 2 * x")})
    fixture.git(root, "switch", "-q", "main")
    fixture.commit(root, {"pkg/extra.py": "from pkg.core import Box\n\n\ndef box():\n    return Box()\n"})
    return root, base


@pytest.fixture
def reads(monkeypatch):
    got: list[str] = []
    real = gitread._read_blobs

    def counted(r, want):
        got.extend(want)
        return real(r, want)

    monkeypatch.setattr(gitread, "_read_blobs", counted)
    return got


COMMANDS = [
    ["map", "--preload"], ["map"], ["map", "--for", "pkg/core.py"], ["map", "--doc-refs"],
    ["map", "--imports"], ["map", "--imports", "--for", "pkg/core.py"],
    ["tree"], ["forest"], ["diff", "main", "topic"], ["tests", "main", "topic"],
    ["merge-check", "topic", "--onto", "main"], ["merge-check", "--order", "topic", "other", "--onto", "main"],
    ["suspects", "HEAD"], ["baseline"],
]


@pytest.mark.parametrize("argv", COMMANDS, ids=" ".join)
def test_each_command_reads_each_blob_at_most_once(repo, reads, argv, capsys):
    root, _ = repo
    code = cli.main([*argv, "--repo", str(root)])
    capsys.readouterr()
    assert code in (0, 1)
    twice = {b: n for b, n in collections.Counter(reads).items() if n > 1}
    assert not twice, f"rco {' '.join(argv)} read a blob more than once: {twice}"


@pytest.mark.parametrize("argv", COMMANDS, ids=" ".join)
def test_a_warm_facts_store_reads_no_blob(repo, reads, argv, capsys, monkeypatch):
    """Card 1582: a second run of the same command, with the facts store filled by the first,
    reads no blob from git: every fact a command takes from a file is kept by blob id."""
    monkeypatch.setenv("RCO_SUSPECTS_CLASSIFIER_MODE", "off")
    monkeypatch.setenv("RCO_CONCEPTS_CLASSIFIER_MODE", "off")
    root, _ = repo
    code = cli.main([*argv, "--repo", str(root)])
    assert code in (0, 1)
    assert reads, "the cold run read nothing; the test proves nothing"
    cold = capsys.readouterr().out
    reads.clear()
    assert cli.main([*argv, "--repo", str(root)]) == code
    if argv != ["map", "--preload"]:  # its report says what it did: published, then not moved
        assert capsys.readouterr().out == cold, "the warm run printed something else"
    assert not reads, f"warm rco {' '.join(argv)} read {len(reads)} blob(s) the store holds"


def test_a_changed_file_is_read_and_its_stored_facts_are_not_reused(repo, reads, capsys):
    """The keys hold blob ids: after a commit changes one file, the next map reads only
    that file (and the manifests are kept by their own blob ids)."""
    root, _ = repo
    assert cli.main(["map", "--repo", str(root)]) == 0
    fixture.commit(root, {"pkg/core.py": FILES["pkg/core.py"] + "\n\ndef sub(a, b):\n    return a - b\n"})
    reads.clear()
    assert cli.main(["map", "--repo", str(root)]) == 0
    out = capsys.readouterr().out
    assert "sub" in out
    assert len(reads) <= 2, reads


def test_suspects_shadow_mode_reads_each_blob_at_most_once(repo, reads, capsys):
    """shadow scoring reuses the run's memoized blobs: no blob is read from git twice."""
    root, _ = repo
    code = cli.main(["suspects", "HEAD", "--repo", str(root), "--classifier-mode", "shadow",
                     "--shadow-log", str(root.parent / "shadow.jsonl")])
    capsys.readouterr()
    assert code in (0, 1)
    assert (root.parent / "shadow.jsonl").is_file()
    twice = {b: n for b, n in collections.Counter(reads).items() if n > 1}
    assert not twice, f"rco suspects --classifier-mode shadow read a blob more than once: {twice}"
