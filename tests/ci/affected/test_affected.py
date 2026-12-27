"""rco tests (test selection from a diff) and the staged / working-tree snapshots."""
import json

from rco import cli
from rco.core import fixture, gitread
from rco.ci.affected import affected, is_doc, is_infra, is_test, readers_by_path, select, selection
from rco.core.diff import diff
from rco.core.output import Exit


def test_is_test():
    assert is_test("tests/test_a.py") and is_test("pkg/a_test.py")
    assert not is_test("tests/conftest.py") and not is_test("tests/helpers.py")
    assert not is_test("tests/fixtures/app/cli.py")
    assert is_test("svc/store_test.go") and not is_test("svc/store.go")
    assert is_test("web/a.test.ts") and is_test("web/a.spec.js") and is_test("web/__tests__/a.js")
    assert not is_test("web/test.js")
    assert is_test("crates/core/tests/api.rs") and not is_test("crates/core/tests/data/x.rs")


def test_select_follows_imports_both_ways_in_time():
    head = {"tests/test_b.py": ("src/b.py",), "src/b.py": ("src/a.py",), "tests/test_c.py": ()}
    base = {"tests/test_old.py": ("src/gone.py",)}
    paths = ["src/a.py", "src/b.py", "tests/test_b.py", "tests/test_c.py", "tests/test_old.py"]
    files, tests, run_all, _ = select(["src/a.py"], paths, [base, head])
    assert files == ("src/a.py", "src/b.py", "tests/test_b.py")
    assert tests == ("tests/test_b.py",) and not run_all
    _, tests, _, _ = select(["src/gone.py"], paths, [base, head])
    assert tests == ("tests/test_old.py",)  # the importer of a deleted file, from BASE


def test_a_go_package_is_one_unit_for_selection():
    # card 1425: a Go test file compiles with every file of its directory, with no import
    graph = {"calc/add.go": (), "calc/mul.go": (), "calc/add_test.go": (), "calc/mul_test.go": (),
             "show/show.go": ("calc/add.go",), "show/show_test.go": (), "units/units_test.go": ()}
    paths = sorted(graph)
    s = selection(["calc/mul.go"], paths, [graph])
    assert s.tests == ("calc/add_test.go", "calc/mul_test.go", "show/show_test.go")
    assert dict(s.why)["calc/mul_test.go"] == "reaches calc/mul.go (changed)"
    assert dict(s.why)["show/show_test.go"].startswith("reaches show/show.go -> calc/")
    # Python has no package scope: a sibling module is not a reader
    py = {"pkg/a.py": (), "pkg/b.py": (), "pkg/test_b.py": ("pkg/b.py",)}
    assert selection(["pkg/a.py"], sorted(py), [py]).tests == ()


def test_each_selected_test_says_why(tmp_path):
    # card 1414: every picked test file and node carries its reason in the JSON
    repo, base = fixture.make_repo(tmp_path / "r", {
        "app/a.py": "def a():\n    return 1\n", "app/b.py": "from app.a import a\n\n\ndef b():\n    return a()\n",
        "tests/test_b.py": "from app.b import b\n\n\ndef test_b():\n    assert b() == 1\n\n\ndef test_other():\n    pass\n"})
    head = fixture.commit(repo, {"app/a.py": "def a():\n    return 2\n"})
    r = affected(repo, base, head)
    assert r.nodes == ("tests/test_b.py::test_b",)
    assert dict(r.why) == {"tests/test_b.py": "reaches app/b.py -> app/a.py (changed)",
                           "tests/test_b.py::test_b": "uses b"}


def test_select_unnamed_data_means_run_all_unless_ignored_and_conftest_scopes():
    paths = ["data.csv", "tests/test_a.py", "tests/unit/test_b.py", "tests/unit/conftest.py"]
    _, tests, run_all, reasons = select(["data.csv"], paths, [{}])
    assert run_all and tests == ()
    assert reasons == ("data.csv: not code and no code file names it, so its readers are unknown",)
    _, _, run_all, _ = select(["data.csv"], paths, [{}], ignore=["*.csv"])
    assert not run_all
    _, tests, run_all, _ = select(["tests/unit/conftest.py"], paths, [{}])
    assert tests == ("tests/unit/test_b.py",) and not run_all


def test_is_infra_and_is_doc():
    for p in ("pyproject.toml", "setup.cfg", "setup.py", "tox.ini", "pytest.ini", "conftest.py",
              "requirements.txt", "requirements-dev.in", "constraints.txt", "web/package.json",
              "go.mod", "Cargo.lock", "Makefile", "rco.toml", ".github/workflows/ci.yml",
              "web/jest.config.js"):
        assert is_infra(p), p
    for p in ("tests/conftest.py", "tests/fixtures/app/pyproject.toml", "src/setup_utils.py",
              "requirements.md", "docs/index.md"):
        assert not is_infra(p), p
    for p in ("README.md", "docs/guide/a.rst", "CHANGELOG.md", "LICENSE", "NOTICE.txt",
              "docs/img/flow.png", "pkg/notes.adoc"):
        assert is_doc(p), p
    for p in ("tests/fixtures/README.md", "tests/golden/a.md", "data.json", "docs/conf.py",
              "requirements.txt"):
        assert not is_doc(p), p


def test_docs_only_select_nothing():
    paths = ["README.md", "docs/a.md", "src/a.py", "tests/test_a.py"]
    s = selection(["README.md", "docs/a.md"], paths, [{"tests/test_a.py": ("src/a.py",)}])
    assert s.tests == () and not s.run_all and s.reasons == ()
    assert s.docs == ("README.md", "docs/a.md")


def test_infra_is_run_all_even_when_it_is_code():
    paths = ["setup.py", "pyproject.toml", "conftest.py", "tests/test_a.py", "src/a.py"]
    for p in ("setup.py", "pyproject.toml", "conftest.py", ".github/workflows/ci.yml"):
        s = selection([p], paths, [{}])
        assert s.run_all and s.reasons == (f"{p}: test config or infra, so every test may see it",)
    s = selection(["src/a.py", "pyproject.toml"], paths, [{"tests/test_a.py": ("src/a.py",)}])
    assert s.run_all and s.tests == ("tests/test_a.py",)


def test_files_run_or_read_by_path_map_to_the_tests_that_name_them():
    paths = ["ci/report.sh", "data/cases.json", "docs/usage.md", "README.md",
             "tests/helper.py", "tests/test_ci.py", "tests/test_cases.py", "tests/test_docs.py",
             "tests/test_other.py"]
    sources = {
        "tests/test_ci.py": b'subprocess.run(["bash", ROOT / "ci" / "report.sh"])\n',
        "tests/helper.py": b'CASES = json.loads((ROOT / "data/cases.json").read_text())\n',
        "tests/test_cases.py": b"from helper import CASES\n",
        "tests/test_docs.py": b'assert "rco" in (ROOT / "docs" / "usage.md").read_text()\n',
        "tests/test_other.py": b"# data.sh, report.sh.bak and old-report.sh are other files\n",
    }
    graph = {"tests/test_cases.py": ("tests/helper.py",)}
    s = selection(["ci/report.sh"], paths, [graph], sources=[sources])
    assert s.tests == ("tests/test_ci.py",) and not s.run_all
    assert s.by_path == (("ci/report.sh", ("tests/test_ci.py",)),)
    s = selection(["data/cases.json"], paths, [graph], sources=[sources])
    assert s.tests == ("tests/test_cases.py",) and not s.run_all  # through the helper
    s = selection(["docs/usage.md", "README.md"], paths, [graph], sources=[sources])
    assert s.tests == ("tests/test_docs.py",) and s.docs == ("README.md",) and not s.run_all
    assert readers_by_path(["x/a.sh"], [{"t.py": b"data.sh a.sh.bak my-a.sh a.sh."}]) == {
        "x/a.sh": ("t.py",)}
    assert readers_by_path(["pkg/__init__.py"], [{"t.py": b"__init__.py"}]) == {}


REPO = {
    "src/app/__init__.py": "",
    "src/app/core.py": "def f():\n    return 1\n",
    "src/app/cli.py": "from app.core import f\n",
    "tests/helper.py": "import numpy\nfrom app import cli\n",
    "tests/test_cli.py": "from helper import x\n",
    "tests/test_other.py": "import os\n",
    "web/a.ts": "export function a() {}\n",
    "web/a.test.ts": 'import { a } from "./a";\n',
    "README.md": "x\n",
}


def test_affected_on_a_repo_with_sibling_imports_and_js(tmp_path):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"src/app/core.py": "def f():\n    return 2\n"})
    r = affected(repo, s1, s2, cautious=True)
    assert r.changed == ("src/app/core.py",)
    assert r.tests == ("tests/test_cli.py",) and not r.run_all and r.cautious
    # the direct set: test_cli imports the change, but no test in it reaches f
    r = affected(repo, s1, s2)
    assert r.tests == () and r.select == "none" and not r.cautious
    s3 = fixture.commit(repo, {"web/a.ts": "export function a(x) {}\n"})
    assert affected(repo, s2, s3).tests == ("web/a.test.ts",)
    s4 = fixture.commit(repo, {"data.csv": "y\n"})
    r = affected(repo, s3, s4)
    assert r.run_all and r.tests == () and r.select == "all"
    assert r.all_tests == ("tests/test_cli.py", "tests/test_other.py", "web/a.test.ts")
    s5 = fixture.commit(repo, {"README.md": "y\n"})
    r = affected(repo, s4, s5)
    assert not r.run_all and r.tests == () and r.select == "none" and r.docs == ("README.md",)


def test_affected_maps_a_script_a_test_runs_by_path(tmp_path, capsys):
    """The planted-bug miss: a shell script a Python test runs by path, not by import."""
    files = {**REPO, "ci/notice.sh": "echo hi\n",
             "tests/test_notice.py": 'import subprocess\nsubprocess.run(["sh", "ci/notice.sh"])\n'}
    repo, s1 = fixture.make_repo(tmp_path / "r", files)
    s2 = fixture.commit(repo, {"ci/notice.sh": "echo bye\n"})
    r = affected(repo, s1, s2)
    assert r.tests == ("tests/test_notice.py",) and r.select == "tests"
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    obj = json.loads(capsys.readouterr().out)
    assert obj["select"] == "tests" and obj["by_path"] == {"ci/notice.sh": ["tests/test_notice.py"]}
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "markdown"]) == Exit.OK
    assert "select: tests; 1 changed files; 1 of " in capsys.readouterr().out  # card 1682: compact
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--json"]) == Exit.OK
    assert json.loads(capsys.readouterr().out) == obj  # card 1682: JSON with --json


def test_affected_cli_list_and_json(tmp_path, capsys):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"data.csv": "y\n"})
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--list"]) == Exit.OK
    assert capsys.readouterr().out.split() == ["tests/test_cli.py", "tests/test_other.py",
                                               "web/a.test.ts"]
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--ignore", "*.csv", "--list",
                     ]) == Exit.OK
    assert capsys.readouterr().out == "\n"
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    obj = json.loads(capsys.readouterr().out)
    assert obj["schema"] == "rco.tests/1" and obj["run_all"] is True and obj["select"] == "all"
    s3 = fixture.commit(repo, {"README.md": "z\n"})
    assert cli.main(["tests", "--repo", str(repo), s2, s3, "--format", "json"]) == Exit.OK
    obj = json.loads(capsys.readouterr().out)
    assert obj["select"] == "none" and obj["tests"] == [] and obj["docs"] == ["README.md"]
    assert cli.main(["tests", "--repo", str(repo), s2, s3, "--format", "markdown"]) == Exit.OK
    assert "no tests needed" in capsys.readouterr().out  # card 1682: compact summary


def test_snapshots_leave_the_index_alone_and_are_stable(tmp_path, capsys):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    (repo / "src/app/core.py").write_text("def f(x):\n    return 2\n")
    fixture.git(repo, "add", "src/app/core.py")
    (repo / "web/a.ts").write_text("export function a(y) {}\n")  # unstaged
    (repo / "web/b.ts").write_text("export function b() {}\n")  # untracked
    before = fixture.git(repo, "status", "--porcelain", "--untracked-files=all")
    staged = gitread.snapshot(repo, "staged")
    work = gitread.snapshot(repo, "worktree")
    assert staged == gitread.snapshot(repo, "staged") and work == gitread.snapshot(repo, "worktree")
    assert fixture.git(repo, "status", "--porcelain", "--untracked-files=all") == before
    assert fixture.git(repo, "rev-parse", "HEAD").strip() == s1
    assert affected(repo, None, None, "staged").changed == ("src/app/core.py",)
    assert affected(repo, None, None, "worktree").changed == (
        "src/app/core.py", "web/a.ts", "web/b.ts")
    d = diff(repo, None, None, "staged")
    assert d.base == s1 and [c.path for c in d.changes] == ["src/app/core.py"]
    assert cli.main(["diff", "--repo", str(repo), "--worktree", "--format", "json"]) == Exit.FINDINGS
    paths = {c["path"] for c in json.loads(capsys.readouterr().out)["changes"]}
    assert paths == {"src/app/core.py", "web/a.ts", "web/b.ts"}
    assert cli.main(["diff", "--repo", str(repo), "--staged", "HEAD", "HEAD"]) == Exit.USAGE


def test_every_language_has_build_files_that_select_every_test():
    """A new language must name its build files here, or say it has none."""
    from rco.ci.affected import BUILD_FILES, NO_BUILD_FILES
    from rco.core import edges
    from rco.registry import LANG_OF

    langs = set(LANG_OF.values()) | {"python"}
    assert langs <= set(BUILD_FILES) | NO_BUILD_FILES, langs - set(BUILD_FILES) - NO_BUILD_FILES
    assert not NO_BUILD_FILES & set(BUILD_FILES)
    for lang, names in BUILD_FILES.items():
        assert names, lang
        for n in names:
            sample = n.replace("*", "x")
            for path in (sample, f"app/{sample}", f"a/b/c/{sample}"):
                assert is_infra(path), (lang, path)
            assert not is_infra(f"tests/fixtures/{sample}"), (lang, sample)  # a fixture is test data
            assert is_infra(f"test/{sample}") and is_infra(f"app/tests/Util/{sample}"), (lang, sample)
            _, tests, run_all, _ = select([f"app/{sample}"], ["app/Fix.test.js"], [{}],
                                         sources=[{"src/Reader.kt": f'"{sample}"'.encode()}])
            assert run_all, (lang, sample)  # a file that only names it does not read it
    suffixes = getattr(edges, "MANIFEST_SUFFIXES", ())
    for n in edges.MANIFEST_NAMES + tuple("x" + s for s in suffixes):  # the manifests edges read
        assert is_infra(n) and is_infra(f"a/{n}"), n


def test_a_build_file_a_source_file_only_mentions_still_runs_everything():
    srcs = [{"build-logic/src/main/kotlin/Bnd.kt": b'val f = "build.gradle.kts"'}]
    for p in ("okhttp/build.gradle.kts", "Lib/Lib.csproj", "Directory.Build.props", "pom.xml",
              "gradle/libs.versions.toml"):
        sel = selection([p], ["a/T.java"], [{}], sources=srcs if p.endswith(".kts") else ())
        assert sel.run_all and not sel.tests, p
    assert not is_infra("notes/build-gradle.txt") and not is_infra("tests/fixtures/pom.xml")


def test_a_build_file_in_a_test_directory_that_a_project_file_names_runs_everything():
    srcs = [{"test/Lib.Tests/Lib.Tests.csproj":
             b'<Project><ProjectReference Include="../TestUtils/TestUtils.csproj"/></Project>'}]
    sel = selection(["test/TestUtils/TestUtils.csproj"], ["test/Lib.Tests/T.cs"], [{}], sources=srcs)
    assert sel.run_all and not sel.tests
    for p in ("tests/TestUtils/TestUtils.csproj", "test/Directory.Build.props", "tests/pom.xml"):
        assert selection([p], [], [{}]).run_all, p


def test_infra_files_under_every_fixture_directory_are_test_data():
    """A name dropped from _FIXTURE_DIRS would make a fixture project's build file run every test."""
    from rco.ci.affected import _FIXTURE_DIRS
    assert _FIXTURE_DIRS == {"fixtures", "testdata", "test_data", "golden", "__tests__"}
    for d in ("fixtures", "testdata", "test_data", "golden", "__tests__"):
        for name in ("pom.xml", "App.csproj", "build.gradle.kts", "pyproject.toml", "composer.json"):
            assert not is_infra(f"x/{d}/app/{name}"), (d, name)
    for d in ("test", "tests"):
        assert is_infra(f"x/{d}/app/pom.xml"), d


def test_a_name_two_files_share_needs_the_directory_too():
    """card 1410: code naming the root README does not read docs/README.md."""
    paths = ["README.md", "docs/README.md", "tests/test_a.py", "src/fx.py", "tests/test_b.py"]
    src = {"src/fx.py": b'FILES = {"README.md": "x"}\n',
           "tests/test_a.py": b'ROOT / "docs" / "README.md"\n',
           "tests/test_b.py": b'open("docs/README.md")\n'}
    assert readers_by_path(["docs/README.md"], [src], paths) == {
        "docs/README.md": ("tests/test_a.py", "tests/test_b.py")}
    # src/fx.py only writes a README.md into a fixture tree (card 1410)
    assert readers_by_path(["README.md"], [src], paths) == {
        "README.md": ("tests/test_a.py", "tests/test_b.py")}
    # a name only one file has keeps the plain name match
    assert readers_by_path(["docs/setup.md"], [{"t.py": b"setup.md"}], ["docs/setup.md"]) == {
        "docs/setup.md": ("t.py",)}


def test_prose_and_written_fixture_names_do_not_read_a_file():
    """card 1410: a docs-only change selected 105 test files, because a fixture module
    every test imports wrote a README.md into a tmp tree. A comment, a docstring, a
    dict key or `tmp_path / name` in a file that builds no repo path is not a read."""
    paths = ["README.md", "docs/guide.md"]
    src = {
        "src/fixture.py": b'FILES = {"README.md": "# fixture"}\n\n\ndef make(tmp_path):\n'
                          b'    (tmp_path / "README.md").write_text("x")\n',
        "tests/test_prose.py": b'"""Checks what README.md says."""\n# see README.md\n\n\n'
                               b'def test_x():\n    """README.md."""\n',
        "tests/test_reads.py": b'from pathlib import Path\n\nROOT = Path(__file__).parents[1]\n'
                               b'DOCS = {"README.md": "top"}\n\n\ndef test_x():\n'
                               b'    assert all((ROOT / k).exists() for k in DOCS)\n',
        "tests/test_cwd.py": b'def test_x(tmp_path):\n    assert open("README.md").read()\n',
        "tests/test_spelled.py": b'def test_x(tmp_path):\n    run(["check", "docs/guide.md"])\n',
    }
    assert readers_by_path(["README.md", "docs/guide.md"], [src], paths) == {
        "README.md": ("tests/test_cwd.py", "tests/test_reads.py"),
        "docs/guide.md": ("tests/test_spelled.py",)}


def test_a_new_module_selects_the_tests_that_walk_its_directory():
    """card 1410: release went red after a new src module, because the test that
    scans every module under src/ for language branches imports none of them."""
    scan = (b'from pathlib import Path\n\nSRC = Path(__file__).resolve().parents[1] / "src" / "pkg"\n\n\n'
            b'def test_no_branches():\n    for p in SRC.rglob("*.py"):\n        assert p.read_text()\n')
    tmp = b'def test_tmp(tmp_path):\n    assert not list(tmp_path.rglob("*.py"))\n'
    docs = b'import os\n\n\ndef test_docs():\n    assert os.listdir("docs")\n'
    head = {"tests/test_scan.py": scan, "tests/test_tmp.py": tmp, "tests/test_docs.py": docs,
            "src/pkg/new.py": b"def f():\n    return 1\n"}
    paths = [*head, "docs/a.md"]
    s = selection(["src/pkg/new.py"], paths, [{}], sources=[{}, head])
    assert s.tests == ("tests/test_scan.py",) and not s.run_all
    assert s.scans == (("src/pkg/new.py", ("tests/test_scan.py",)),)
    s = selection(["docs/a.md"], paths, [{}], sources=[{}, head])
    assert s.tests == ("tests/test_docs.py",) and s.docs == ()
    # a scan only adds: a data file no code names still runs everything
    data = {"tests/test_data.py": b'from pathlib import Path\n\n\ndef test_d():\n'
                                  b'    assert list(Path("tests/data").iterdir())\n'}
    s = selection(["tests/data/x.bin"], ["tests/data/x.bin", *data], [{}], sources=[{}, data])
    assert s.run_all and s.tests == ("tests/test_data.py",)


def test_a_file_base_and_head_share_is_read_and_parsed_once(tmp_path, monkeypatch):
    """card 1431: base and head hold mostly the same blobs; the answer is the same, the work is not doubled."""
    import ast
    from rco.ci.affected import path_readers
    paths = ["README.md", "tests/test_a.py"]
    src = {"tests/test_a.py": b'"""doc"""\nopen("README.md")\n'}
    seen = []
    real = path_readers.code_text
    monkeypatch.setattr(path_readers, "code_text", lambda text, written=False: seen.append(text) or real(text, written))
    assert readers_by_path(["README.md"], [src, dict(src)], paths) == readers_by_path(["README.md"], [src], paths)
    assert len(seen) == 2  # one call per run above, not one per source
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"src/app/core.py": "def f():\n    return 2\n", "src/app/new.py": "x = 1\n"})
    parsed = []
    parse = ast.parse
    monkeypatch.setattr(ast, "parse", lambda *a, **k: parsed.append(k.get("filename")) or parse(*a, **k))
    affected(repo, s1, s2)
    assert parsed.count("src/app/cli.py") == 1  # the same blob at s1 and s2, though the file set (and its edge facts) differ


def test_code_runs_are_built_only_for_files_whose_raw_text_names_a_changed_file(tmp_path, monkeypatch):
    """card 1480: a cold `rco tests` tokenized the code text of every Python file; only a file
    whose raw text names a changed file can be its reader, so only those get code runs, and
    the readers found are the same as from the bytes."""
    from rco.ci import affected as aff
    from rco.core.sources import Sources
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    files = {
        "README.md": "# top\n",
        "docs/README.md": "# docs\n",
        "src/fx.py": 'FILES = {"README.md": "x"}\n',
        "tests/test_a.py": 'ROOT / "docs" / "README.md"\n',
        "tests/test_b.py": 'open("docs/README.md")\n',
        "tests/test_prose.py": '"""Checks what README.md says."""\n# see README.md\n\n\ndef test_x():\n    pass\n',
        "tests/test_other.py": "def test_y():\n    assert 1\n",
        "src/plain.py": "VALUE = 2\n",
        "notes.txt": "README.md\n",
    }
    root, sha = fixture.make_repo(tmp_path / "r", files)
    ents = gitread.ls_tree(root, sha)
    paths = [e.path for e in ents]
    built = []
    real = aff.CodeNameReader.build

    def spy(self, path, data):
        built.append(path)
        return real(self, path, data)

    monkeypatch.setattr(aff.CodeNameReader, "build", spy)
    for changed in (["README.md"], ["docs/README.md"], ["README.md", "docs/README.md"]):
        src = Sources(root, ents)
        by_bytes = {p: files[p].encode() for p in paths}
        got = readers_by_path(changed, [src], paths)
        assert got == readers_by_path(changed, [by_bytes], paths), changed
        raw_names = {p for p in paths if p.endswith(".py") and b"README.md" in files[p].encode()}
        assert set(built) <= raw_names, (changed, built)
        assert "tests/test_other.py" not in built and "src/plain.py" not in built
    assert "tests/test_prose.py" in built  # named only in prose: its code runs decide
