"""Cards 1590-1592: after a commit changes one file, a command with a warm facts store reads
only that file's blob, and prints what a run with an empty store prints."""
from __future__ import annotations

import shutil

import pytest

from rco import cli
from rco.core import fixture, gitread

FILES = {
    "pyproject.toml": '[project]\nname = "pkg"\n[project.scripts]\npkg = "pkg.use:twice"\n',
    "pkg/__init__.py": "",
    "pkg/core.py": "def add(a, b):\n    return a + b\n\n\nclass Box:\n    def get(self):\n        return 1\n",
    "pkg/use.py": "from pkg.core import add\n\n\ndef twice(x):\n    return add(x, x)\n",
    "tests/test_core.py": "from pkg.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    "tests/test_files.py": "from pathlib import Path\n\nROOT = Path(__file__).parent.parent\n\n\n"
                           "def test_use_is_there():\n    assert (ROOT / 'pkg' / 'use.py').exists()\n",
    "web/package.json": '{"name": "web", "main": "index.js"}\n',
    "web/index.js": "const lib = require('./lib');\nfunction run() { return lib.go(); }\nmodule.exports = { run };\n",
    "web/lib.js": "function go() { return 1; }\nmodule.exports = { go };\n",
    "README.md": "# pkg\n\nSee [core](pkg/core.py), pkg/use.py and `--flag`.\n",
}
CHANGE = "pkg/use.py"


@pytest.fixture
def repo(tmp_path):
    root, base = fixture.make_repo(tmp_path / "r", FILES)
    fixture.git(root, "switch", "-q", "-c", "other", base)
    fixture.commit(root, {"pkg/core.py": FILES["pkg/core.py"].replace("a + b", "b + a")})
    fixture.git(root, "switch", "-q", "main")
    x = fixture.commit(root, {"pkg/extra.py": "from pkg.core import Box\n\n\ndef box():\n    return Box()\n"})
    return root, base, x


@pytest.fixture
def reads(monkeypatch):
    got: list[str] = []
    real = gitread._read_blobs

    def counted(r, want):
        got.extend(want)
        return real(r, want)

    monkeypatch.setattr(gitread, "_read_blobs", counted)
    return got


# (argv before the change, argv after it); X is main before, C the one-file change on top
CASES = {
    "map": (["map"], ["map"]),
    "map --for": (["map", "--for", "pkg/core.py"], ["map", "--for", "pkg/core.py"]),
    "forest": (["forest"], ["forest"]),
    "tests": (["tests", "B", "X"], ["tests", "X", "C"]),
    "tests --list": (["tests", "--list", "B", "X"], ["tests", "--list", "X", "C"]),
    "merge-check --order": (["merge-check", "--order", "other", "main", "--onto", "B"],
                            ["merge-check", "--order", "other", "chg", "--onto", "X"]),
    "baseline": (["baseline"], ["baseline"]),
}


def _run(root, argv, capsys):
    code = cli.main([*argv, "--repo", str(root)])
    assert code in (0, 1)
    return code, capsys.readouterr().out


@pytest.mark.parametrize("case", list(CASES))
def test_a_one_file_change_reads_only_that_file(repo, reads, case, capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_SUSPECTS_CLASSIFIER_MODE", "off")
    monkeypatch.setenv("RCO_CONCEPTS_CLASSIFIER_MODE", "off")
    root, base, x = repo
    sub = {"B": base, "X": x}
    before, after = CASES[case]
    _run(root, [sub.get(a, a) for a in before], capsys)
    c = fixture.commit(root, {CHANGE: FILES[CHANGE] + "\n# one more line\n"})
    fixture.git(root, "branch", "-f", "chg", c)
    sub["C"] = c
    argv = [sub.get(a, a) for a in after]
    # the changed file at both ends of the change is what changed
    changed = {fixture.git(root, "rev-parse", f"{r}:{CHANGE}").strip() for r in (c, x)}
    reads.clear()
    got = _run(root, argv, capsys)
    if case.startswith("tests"):  # picking the nodes of a test the change reaches reads that test
        changed |= {fixture.git(root, "rev-parse", f"{c}:{t}").strip()
                    for t in FILES if t.startswith("tests/") and t in got[1]}
    assert set(reads) <= changed, f"rco {case} read {len(set(reads) - changed)} unchanged blob(s)"
    # the uncached answer: an empty facts store and no repo store
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "fresh.db"))
    shutil.rmtree(root / ".rco", ignore_errors=True)
    assert _run(root, argv, capsys) == got


def test_stored_repo_facts_equal_the_built_ones(repo):
    """facts_to_json keeps every field and every mapping's order (card 1590)."""
    from rco.core.edges import repo_facts
    from rco.lang.facts import RepoFacts, facts_from_json, facts_to_json
    root, _, x = repo
    ents = gitread.ls_tree(root, x)
    data = gitread.read_blobs(root, [e.blob for e in ents])
    f = repo_facts(frozenset(e.path for e in ents), {e.path: data[e.blob] for e in ents})
    back = facts_from_json(facts_to_json(f))
    assert back == f
    for name in RepoFacts.__dataclass_fields__:
        a, b = getattr(f, name), getattr(back, name)
        assert type(a) is type(b) or isinstance(a, dict) and isinstance(b, dict), name
        if isinstance(a, dict):
            assert list(a) == list(b), name
        if isinstance(a, dict):
            assert list(a) == list(b), name


# --- the nodes `tests` picks in the candidate test files (card 1592) ---------------
TEST_FILES = {
    "pyproject.toml": FILES["pyproject.toml"],
    "pkg/__init__.py": "",
    "pkg/core.py": FILES["pkg/core.py"],
    "pkg/use.py": "from pkg.core import add\n\n\ndef twice(x):\n    return add(x, x)\n\n\ndef thrice(x):\n    return add(x, add(x, x))\n",
    "tests/test_twice.py": "from pkg.use import twice\n\n\ndef test_twice():\n    assert twice(1) == 2\n",
    "tests/test_thrice.py": "from pkg.use import thrice\n\n\ndef test_thrice():\n    assert thrice(1) == 3\n",
    "tests/test_both.py": "from pkg import use\n\n\nclass TestBoth:\n    def test_a(self):\n        assert use.twice(1) == 2\n\n"
                          "    def test_b(self):\n        assert use.thrice(1) == 3\n",
    "tests/test_walk.py": "from pathlib import Path\n\nROOT = Path(__file__).parent.parent\n\n\n"
                          "def test_modules():\n    assert list((ROOT / 'pkg').rglob('*.py'))\n",
}


@pytest.fixture
def cand(tmp_path):
    root, base = fixture.make_repo(tmp_path / "c", TEST_FILES)
    return root, base


@pytest.mark.parametrize("flags", [[], ["--list"], ["--list", "--cautious"]])
def test_tests_after_a_one_file_change_reads_only_the_changed_file(cand, reads, flags, capsys, tmp_path, monkeypatch):
    """The test files the change reaches are candidates, not changes: their node facts are in the
    store by blob id, so `tests` reads the changed file at both ends and nothing else."""
    root, base = cand
    use = TEST_FILES["pkg/use.py"]
    x = fixture.commit(root, {"pkg/use.py": use.replace("add(x, x)\n", "add(x, 1) + x - 1\n", 1)})
    _run(root, ["tests", *flags, base, x], capsys)  # the store learns the test files this kind of change reaches
    c = fixture.commit(root, {"pkg/use.py": use.replace("add(x, x)\n", "add(x, 0) + x\n", 1)})
    changed = {fixture.git(root, "rev-parse", f"{r}:pkg/use.py").strip() for r in (c, x)}
    reads.clear()
    got = _run(root, ["tests", *flags, x, c], capsys)
    assert set(reads) <= changed and len(reads) <= 2, f"rco tests read {len(set(reads) - changed)} unchanged blob(s)"
    assert "test_twice" in got[1]  # the change still reaches the test that calls it
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "fresh.db"))
    shutil.rmtree(root / ".rco", ignore_errors=True)
    assert _run(root, ["tests", *flags, x, c], capsys) == got


def test_a_second_run_on_the_same_store_reads_nothing_more(cand, capsys):
    root, base = cand
    gitread.BLOB_READS.clear()
    shutil.rmtree(root / ".rco", ignore_errors=True)
    _run(root, ["tests", "--list", base, base], capsys)
    first = len(gitread.BLOB_READS)
    _run(root, ["tests", "--list", base, base], capsys)
    assert len(gitread.BLOB_READS) == first  # a second run on the same store reads nothing more
