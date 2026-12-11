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


@pytest.mark.parametrize("argv", [["map", "--preload"], ["tree"]], ids=" ".join)
def test_a_warm_facts_store_reads_no_stored_blob(repo, reads, argv, capsys):
    """A second run, with the facts store holding every file's nodes, reads from git only
    the blobs that are not source facts: the manifests that decide the module layout.
    map, forest and map --doc-refs still read the files their import edges and doc links
    come from: the store keys those facts by text, not by blob (card 1574 note)."""
    root, _ = repo
    assert cli.main([*argv, "--repo", str(root)]) == 0
    first = set(reads)
    reads.clear()
    assert cli.main([*argv, "--repo", str(root)]) == 0
    capsys.readouterr()
    pyproject = {e.blob for e in gitread.ls_tree(root, gitread.resolve(root, "HEAD"))
                 if e.path == "pyproject.toml"}
    assert first, "the cold run read nothing; the test proves nothing"
    assert set(reads) <= pyproject, f"warm rco {' '.join(argv)} read stored blobs again"
