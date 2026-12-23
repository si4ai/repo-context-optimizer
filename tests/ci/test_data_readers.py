"""Readers of non-code data and config files (card 1626): by glob in every language, by a
declared mapping in rco.toml, and a manifest change that touches only metadata keys."""
from __future__ import annotations

import collections
import json

import pytest

from rco import cli
from rco.ci import data_readers
from rco.ci.affected import affected, selection
from rco.core import config, fixture, gitread
from rco.core.config import Readers
from rco.core.output import UsageError

# one test file per language, each reading verify/*.json through a glob of that language
GLOB_READERS = {
    "js": ("web/a.test.js", 'const fs = require("fs");\nconst files = glob.sync("verify/*.json");\n'),
    "ts": ("web/b.spec.ts", "const files = fs.readdirSync('verify').filter(minimatch('verify/*.json'));\n"),
    "go": ("svc/a_test.go", 'package svc\n\nfunc TestX() {\n\tfilepath.Match("verify/*.json", name)\n}\n'),
    "rust": ("crates/x/tests/api.rs", 'fn t() {\n    let it = glob::glob("verify/*.json");\n}\n'),
    "java": ("src/test/java/ATest.java",
             'class ATest {\n  void t() { FileSystems.getDefault().getPathMatcher("glob:verify/*.json"); }\n}\n'),
    "csharp": ("App.Tests/ATests.cs",
               'class ATests { void T() { Directory.GetFiles(dir, "*.json"); } }\n'),
    "kotlin": ("src/test/kotlin/ATest.kt", 'class ATest { fun t() { File("verify").walk().filter { it.matches("verify/*.json") } } }\n'),
    "php": ("tests/ATest.php", "<?php\nclass ATest { function t() { glob('verify/*.json'); } }\n"),
    "ruby": ("spec/a_spec.rb", 'RSpec.describe "a" do\n  Dir.glob("verify/*.json")\nend\n'),
    "swift": ("Tests/ATests.swift", 'final class ATests { func t() { glob("verify/*.json") } }\n'),
}
PY_GLOB = ("tests/test_a.py", 'from pathlib import Path\n\n\ndef test_a():\n'
           '    for f in Path(__file__).parent.parent.glob("verify/*.json"):\n        f.read_text()\n')


def _select(changed, files, readers=(), inert=frozenset()):
    paths = sorted(files) + [c for c in changed if c not in files]
    graph = {p: () for p in paths}
    srcs = {p: t.encode() for p, t in files.items()}
    return selection(changed, paths, [graph], sources=[srcs, srcs], readers=readers, inert=inert)


@pytest.mark.parametrize("lang", sorted(GLOB_READERS))
def test_a_data_file_is_read_by_a_glob_in_every_language(lang):
    path, text = GLOB_READERS[lang]
    s = _select(["verify/a.json"], {path: text, "verify/a.json": "{}"} | {"README.md": "x"})
    assert s.tests == (path,) and not s.run_all, s.reasons
    assert dict(s.why)[path] == "globs for verify/a.json"


def test_a_python_glob_for_a_kind_of_file_reads_the_data_file():
    path, text = PY_GLOB
    s = _select(["verify/a.json"], {path: text})
    assert s.tests == (path,) and not s.run_all


def test_a_data_file_no_glob_matches_keeps_the_full_suite():
    # *.tsv does not see a .json; the walk of every file stands in for no one
    walk = ("tests/test_w.py", 'from pathlib import Path\n\n\ndef test_w():\n'
            '    list(Path(__file__).parent.parent.rglob("*"))\n')
    s = _select(["verify/a.json"], {"web/a.test.js": 'glob.sync("verify/*.tsv")\n', walk[0]: walk[1]})
    assert s.run_all
    assert s.reasons == ("verify/a.json: not code and no code file names it, so its readers are unknown",)


def test_a_glob_sees_a_path_from_any_directory_level_down():
    assert data_readers.sees("*.tsv", "a/b/c.tsv") and data_readers.sees("verify/*.json", "x/verify/y.json")
    assert data_readers.sees("**/*.csv", "a/b.csv") and data_readers.sees("data/{a,b}.json", "data/b.json")
    assert data_readers.sees("./verify/*.json", "verify/a.json")
    assert not data_readers.sees("verify/*.json", "verify/sub/a.json")
    assert not data_readers.sees("*.json", "a.jsonl")


def test_glob_literals_take_path_globs_only():
    text = b"""a = "verify/*.json"; b = 'x * y'; c = "^.*$"; d = "*"; e = "**"; f = "glob:data/**/*.tsv"
    g = "re.*\\.json"; h = "/* not a string */"; i = "*.*"; """
    assert data_readers.glob_literals(text) == ["data/**/*.tsv", "verify/*.json"]
    sh = b'for f in verify/*.json; do cat "$f"; done\nrm -f $dir*\necho $((2*3))\n'
    assert data_readers.glob_literals(sh, shell=True) == ["verify/*.json"]
    assert data_readers.glob_literals(sh) == []


def test_a_shell_script_that_globs_a_data_file_reads_it():
    files = {"ci/run.sh": "for f in verify/*.json; do\n  jq . \"$f\"\ndone\n", "tests/test_r.py": "import ci\n"}
    got = data_readers.readers_by_glob(["verify/a.json", "verify/a.py"], {p: t.encode() for p, t in files.items()})
    assert got == {"verify/a.json": ("ci/run.sh",)}


def test_each_kind_of_data_file_selects_its_reader_and_the_unknown_one_falls_back():
    files = {"tests/test_d.py": ('from pathlib import Path\n\n\ndef test_d():\n    root = Path(__file__).parent.parent\n'
                                 '    for k in ("txt", "json", "tsv", "csv", "yaml", "toml"):\n        pass\n'
                                 '    list(root.glob("data/*.tsv"))\n    list(root.glob("data/*.csv"))\n'
                                 '    list(root.glob("data/*.yaml"))\n    list(root.glob("data/*.toml"))\n'
                                 '    list(root.glob("data/*.txt"))\n    list(root.glob("data/*.json"))\n')}
    for kind in ("txt", "json", "tsv", "csv", "yaml", "toml"):
        s = _select([f"data/x.{kind}"], files)
        assert s.tests == ("tests/test_d.py",) and not s.run_all, kind
    # a kind no reader globs for: the full suite, with its reason
    s = _select(["data/x.xml"], files)
    assert s.run_all and "readers are unknown" in s.reasons[0]


def test_a_reader_by_name_and_a_reader_by_glob_are_both_selected():
    files = {"tests/test_n.py": 'def test_n():\n    open("verify/a.json").read()\n',
             "web/g.test.js": 'glob.sync("verify/*.json")\n'}
    s = _select(["verify/a.json"], files)
    assert s.tests == ("tests/test_n.py", "web/g.test.js") and not s.run_all


# ---- [[tests.readers]] ----

def test_readers_config_parses_and_rejects_bad_tables():
    c = config.parse('[[tests.readers]]\npaths = ["tools/*.txt"]\ntests = ["tests/test_a.py"]\n\n'
                     '[[tests.readers]]\npaths = ["ci/*.toml"]\n')
    assert c.tests_readers == (Readers(("tools/*.txt",), ("tests/test_a.py",)), Readers(("ci/*.toml",), ()))
    for bad in ('[[tests.readers]]\ntests = ["t.py"]\n', '[[tests.readers]]\npaths = "x"\n',
                '[[tests.readers]]\npaths = ["x"]\ntests = [1]\n', '[tests]\nreaders = "x"\n'):
        with pytest.raises(UsageError):
            config.parse(bad)


def test_a_declared_reader_selects_its_tests_and_none_selects_nothing():
    files = {"tests/test_a.py": "def test_a():\n    pass\n", "tests/test_b.py": "def test_b():\n    pass\n"}
    some = (Readers(("tools/words.txt",), ("tests/test_b.py",)),)
    s = _select(["tools/words.txt"], files, some)
    assert s.tests == ("tests/test_b.py",) and not s.run_all
    assert dict(s.why)["tests/test_b.py"] == "tools/words.txt is declared read by it ([[tests.readers]])"
    s = _select(["tools/words.txt"], files, (Readers(("tools/*.txt",), ()),))
    assert s.tests == () and not s.run_all and s.reasons == ()  # read by a CI job only
    assert _select(["tools/words.txt"], files).run_all  # no declaration: the fallback


def test_a_declared_test_that_does_not_exist_keeps_the_full_suite():
    files = {"tests/test_a.py": "def test_a():\n    pass\n"}
    s = _select(["tools/words.txt"], files, (Readers(("tools/*.txt",), ("tests/test_gone.py",)),))
    assert s.run_all
    assert s.reasons == ("tools/words.txt: [[tests.readers]] names tests/test_gone.py but no such test exists, "
                         "so its readers are unknown",)


def test_a_declared_reader_never_narrows_test_config_or_rco_toml():
    files = {"tests/test_a.py": "def test_a():\n    pass\n"}
    every = (Readers(("**",), ()),)
    for p in ("pyproject.toml", "setup.cfg", "Makefile", ".github/workflows/ci.yml", "rco.toml"):
        assert _select([p], files, every).run_all, p


# ---- manifests: a metadata-only change ----

INERT = {
    "pyproject.toml": ('[project]\nname = "p"\nversion = "1"\ndependencies = ["a"]\n[tool.ruff]\nx = 1\n',
                       '[project]\nname = "p"\nversion = "2"\ndescription = "d"\ndependencies = ["a"]\n[tool.ruff]\nx = 1\n',
                       '[project]\nname = "p"\nversion = "1"\ndependencies = ["a", "b"]\n[tool.ruff]\nx = 1\n'),
    "Cargo.toml": ('[package]\nname = "p"\nversion = "1"\n[dependencies]\na = "1"\n',
                   '[package]\nname = "p"\nversion = "2"\nlicense = "MIT"\n[dependencies]\na = "1"\n',
                   '[package]\nname = "p"\nversion = "1"\n[dependencies]\na = "2"\n'),
    "package.json": ('{"name": "p", "version": "1", "dependencies": {"a": "1"}, "scripts": {"test": "x"}}',
                     '{"name": "p", "version": "2", "keywords": ["k"], "dependencies": {"a": "1"}, "scripts": {"test": "x"}}',
                     '{"name": "p", "version": "1", "dependencies": {"a": "1"}, "scripts": {"test": "y"}}'),
    "composer.json": ('{"name": "v/p", "version": "1", "require": {"a": "1"}}',
                      '{"name": "v/p", "version": "2", "homepage": "h", "require": {"a": "1"}}',
                      '{"name": "v/p", "version": "1", "require": {"a": "2"}}'),
}


@pytest.mark.parametrize("name", sorted(INERT))
def test_a_metadata_only_manifest_change_is_inert_and_any_other_is_not(name):
    base, meta, dep = (t.encode() for t in INERT[name])
    assert data_readers.inert_change(name, base, meta)
    assert not data_readers.inert_change(name, base, dep)
    assert not data_readers.inert_change(name, base, base)  # nothing changed
    assert not data_readers.inert_change(name, base, b"not a document {")  # does not parse
    assert not data_readers.inert_change("go.mod", base, meta)  # no metadata keys known


def test_an_inert_manifest_selects_its_readers_not_the_full_suite():
    files = {"tests/test_p.py": 'def test_p():\n    open("pyproject.toml").read()\n'}
    s = _select(["pyproject.toml"], files, inert=frozenset({"pyproject.toml"}))
    assert s.tests == ("tests/test_p.py",) and not s.run_all
    # with no reader at all it still falls back
    s = _select(["pyproject.toml"], {"tests/test_q.py": "def test_q():\n    pass\n"}, inert=frozenset({"pyproject.toml"}))
    assert s.run_all and s.reasons == ("pyproject.toml: not code and no code file names it, so its readers are unknown",)
    # and an inert manifest takes a declared reader: the tests that build the package read it too
    decl = (Readers(("pyproject.toml",), ("tests/test_q.py",)),)
    s = _select(["pyproject.toml"], {"tests/test_q.py": "def test_q():\n    pass\n"}, decl, frozenset({"pyproject.toml"}))
    assert s.tests == ("tests/test_q.py",) and not s.run_all


# ---- through git: affected() and the CLI ----

REPO = {
    "pyproject.toml": '[project]\nname = "p"\nversion = "1"\ndescription = "a"\n',
    "pkg/__init__.py": "",
    "tests/test_v.py": ('from pathlib import Path\n\n\ndef test_v():\n    root = Path(__file__).parent.parent\n'
                        '    assert list(root.glob("verify/*.json"))\n    assert (root / "pyproject.toml").read_text()\n'),
    "tests/test_other.py": "def test_other():\n    pass\n",
    "web/a.test.js": "test('a', () => glob.sync('data/*.tsv'));\n",
    "verify/a.json": "{}\n",
    "data/c.tsv": "a\tb\n",
    "tools/words.txt": "one\n",
}


def test_a_changed_data_file_selects_the_tests_that_read_it(tmp_path):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"verify/a.json": '{"a": 1}\n'})
    r = affected(repo, s1, s2)
    assert r.tests == ("tests/test_v.py",) and not r.run_all
    s3 = fixture.commit(repo, {"data/c.tsv": "a\tc\n"})
    r = affected(repo, s2, s3)
    assert r.tests == ("web/a.test.js",) and not r.run_all
    s4 = fixture.commit(repo, {"tools/words.txt": "two\n"})
    r = affected(repo, s3, s4)
    assert r.run_all  # nothing reads it that rco can see


def test_a_metadata_change_to_pyproject_selects_its_readers_a_dependency_change_all(tmp_path):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"pyproject.toml": REPO["pyproject.toml"].replace('"a"', '"b"')})
    r = affected(repo, s1, s2)
    assert r.tests == ("tests/test_v.py",) and not r.run_all
    s3 = fixture.commit(repo, {"pyproject.toml": REPO["pyproject.toml"] + 'dependencies = ["x"]\n'})
    assert affected(repo, s2, s3).run_all


def test_rco_toml_readers_reach_the_command(tmp_path, capsys):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"tools/words.txt": "two\n"})
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["select"] == "all"
    (repo / "rco.toml").write_text('[[tests.readers]]\npaths = ["tools/words.txt"]\ntests = ["tests/test_other.py"]\n')
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["select"] == "tests" and out["tests"] == ["tests/test_other.py"]
    (repo / "rco.toml").write_text('[[tests.readers]]\npaths = ["tools/*.txt"]\n')
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["select"] == "none"


@pytest.fixture
def reads(monkeypatch):
    got: list[str] = []
    real = gitread._read_blobs

    def counted(r, want):
        got.extend(want)
        return real(r, want)

    monkeypatch.setattr(gitread, "_read_blobs", counted)
    return got


@pytest.mark.parametrize("change", [{"verify/a.json": '{"a": 1}\n'}, {"data/c.tsv": "a\tc\n"},
                                    {"pyproject.toml": REPO["pyproject.toml"].replace('"a"', '"b"')}],
                         ids=["json", "tsv", "pyproject"])
def test_a_data_file_change_reads_each_blob_once_and_a_warm_store_reads_none(tmp_path, reads, change, capsys):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, change)
    argv = ["tests", "--repo", str(repo), s1, s2]
    assert cli.main(argv) == 0
    cold = capsys.readouterr().out
    assert reads
    twice = {b: n for b, n in collections.Counter(reads).items() if n > 1}
    assert not twice, twice
    reads.clear()
    assert cli.main(argv) == 0
    assert capsys.readouterr().out == cold
    assert not reads, f"a warm run read {len(reads)} blob(s)"
