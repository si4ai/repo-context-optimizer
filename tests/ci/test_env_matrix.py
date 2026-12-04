"""The language matrix for the environment-keyed pass record (card 1422).

One case per shipped language and environment component. Each change case
records a green tree in a base environment, changes one component, and
asserts that the record key changes (the digest, or the tree for a lock
file kept in git) and that `rco tests --passed` does not skip. The
same-environment case asserts that it does skip. A case that does not
apply to a language is listed as not applicable in the matrix table in
docs/guide/test-environments.md, and test_docs_matrix_matches checks that
table against CASES and APPLIES here.

Validator reruns it with:

    python -m pytest tests/ci/test_env_matrix.py -q

Mutation check: drop one component from a language's TestEnv in
rco/registry.py (or from env.COMMON); at least one case here must fail.
"""
from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

import pytest

from rco.ci import env, passed
from rco.ci.affected import affected
from rco.registry import LANGUAGES, pick
from tests.ci.test_passed import git, write

ROOT = Path(__file__).resolve().parents[2]
MVN = "mvn.cmd" if os.name == "nt" else "mvn"  # what rco.lang.jvm_testenv.maven runs with no wrapper

CASES = ("same_env_skips", "runtime", "implementation", "runtime_var", "os", "arch", "libc",
         "os_version", "container", "lock_in_tree", "installed_set", "matrix_leg", "env_var", "undetectable")

# a test file rco recognizes for each language; css, sfc, sh and sql have none
TEST_FILE = {
    "csharp": "tests/FooTests.cs", "go": "foo_test.go", "java": "src/test/FooTest.java",
    "js": "src/foo.test.js", "kotlin": "src/test/FooTest.kt", "php": "tests/FooTest.php",
    "python": "tests/test_foo.py", "ruby": "spec/foo_spec.rb", "rust": "tests/foo.rs",
    "swift": "Tests/FooTests.swift", "c": "tests/test_foo.c", "cobol": "tests/TESTFOO.cbl", "terraform": "tests/foo.tftest.hcl",
}
# a probe function runs these commands (and no others) for the installed set
PROBE_RUNS = {"ruby": ["gem list"]}
# the runtime command a probe function runs first: what the runtime cases move
RUNTIME_RUNS = {"js": ["node --version"]}
# a probe function reads the installed set from disk: a file the installed_set case rewrites
ON_DISK = {"js": "node_modules/dep/package.json"}
SOURCE_FILE = {"css": "web/site.css", "graphql": "api/schema.graphql", "proto": "api/shop.proto",
              "pyi": "pkg/foo.pyi", "sfc": "src/App.vue", "sh": "bin/run.sh", "sql": "db/schema.sql"}
# the implementation shows in the runtime probe's output for these
IMPLEMENTATION = {"python": b"pypy 3.12.1 [PyPy 7.3.17]", "java": b"openjdk GraalVM 21",
                  "kotlin": b"openjdk GraalVM 21", "ruby": b"jruby 9.4.8",
                  "go": b"go version go1.22 gccgo (GCC) 14.1.0",
                  "c": b"Ubuntu clang version 18.1.3 (1ubuntu1)"}
SHIPPED = sorted(({lang.name for lang in LANGUAGES}
                  | {p.name for p in (ROOT / "src/rco/lang").iterdir() if (p / "__init__.py").is_file()})
                 - {"stubs"})  # rco.lang.stubs is the stub-edge helper, not a language
# a manifest whose resolved set a `resolved` function reads with no lock in the
# tree, and the faked output of the commands it runs (rco.lang.jvm_testenv,
# rco.lang.csharp.testenv, rco.lang.swift.testenv)
MAVEN_LIST = b"[INFO] --- dependency:3.7.0:list (default-cli) @ app ---\n[INFO]    org.example:lib:jar:1.0:test\n"
DOTNET_LIST = (b'{"version": 1, "projects": [{"path": "<top>/Foo.csproj", "frameworks": [{"framework": "net8.0", '
               b'"topLevelPackages": [{"id": "Lib", "requestedVersion": "1.*", "resolvedVersion": "1.0.0"}]}]}]}')
SWIFT_PINS = '{"pins": [{"identity": "dep", "state": {"revision": "%s", "version": "1.0.0"}}], "version": 2}\n'
RESOLVED = {
    "java": ({"pom.xml": "<project/>\n"}, {f"{MVN} -B --version": b"Apache Maven 3.9.9",
                                           f"{MVN} -B -ntp dependency:list": MAVEN_LIST}),
    "csharp": ({"Foo.csproj": "<Project/>\n"},
               {"dotnet restore Foo.csproj": b"", "dotnet list Foo.csproj package --include-transitive --format json":
                DOTNET_LIST}),
    "swift": ({"Package.swift": "// swift-tools-version:5.9\n"}, {"swift package resolve": b""}),
}
RESOLVED["kotlin"] = RESOLVED["java"]
COMMON_CASES = {"same_env_skips", "os", "arch", "libc", "os_version", "container", "matrix_leg", "env_var",
                "undetectable"}
IMAGE = "registry.example/ci@sha256:" + "1" * 64


def _applies(lang: str) -> set[str]:
    te = pick(lang).test_env if lang in {x.name for x in LANGUAGES} else None
    if te is None or lang not in TEST_FILE:  # docker: its probe has its own cases below
        return set(COMMON_CASES)
    out = COMMON_CASES | {"runtime"} | ({"lock_in_tree", "installed_set"} if te.locks or lang == "python" else set())  # COBOL has no lock
    if _env_vars(te):
        out |= {"runtime_var"}
    return out | ({"implementation"} if lang in IMPLEMENTATION else set())


def _env_vars(te) -> list[str]:
    """The variables a language's defaults read (`env:NAME` in its runtime)."""
    return [c.partition(":")[2] for c in te.runtime if c.startswith("env:")] if te else []


SOURCE_FILE["docker"] = "Dockerfile"  # picked by file name
APPLIES = {lang: _applies(lang) for lang in SHIPPED}
MATRIX = [(lang, case) for lang in SHIPPED for case in CASES if case in APPLIES[lang]]


PROBE = "<probe script>"


def _argv(component: str) -> str:
    """The faked command line a component runs; `probe:LANG` runs `python -c SCRIPT`
    (PATH's python first: the fallback and venv runs are in test_envprobe)."""
    kind, _, arg = component.partition(":")
    if kind == "probe":
        return f"{arg} -c {PROBE}"
    return " ".join(shlex.split(arg))


def _key(argv, known) -> str:
    """The command line as World keys it; a probe function's `-c SCRIPT` reads as PROBE."""
    argv = list(argv)
    if " ".join(argv) not in known and len(argv) == 3 and argv[1] == "-c":
        argv[2] = PROBE
    return " ".join(argv)


class World:
    """The faked runner: probe outputs by command line, platform values, env vars."""

    def __init__(self, monkeypatch, lang: str):
        self.mp, self.lang = monkeypatch, lang
        te = pick(lang).test_env if lang in TEST_FILE else None
        self.runtime = (RUNTIME_RUNS.get(lang, []) + [_argv(c) for c in te.runtime if not c.startswith("env:")]
                        if te else [])
        self.vars = _env_vars(te)
        self.installed = ([_argv(c) for c in te.installed] + PROBE_RUNS.get(lang, [])) if te else []
        self.out = {a: b"v1 " + a.encode() for a in (*self.runtime, *self.installed)}
        self.mp.setattr(env, "_run", lambda argv, cwd: self.out.get(_key(argv, self.out)))
        self.plat = {"system": "Linux", "machine": "x86_64", "libc_ver": ("glibc", "2.39"),
                     "release": "6.8.0-1017-azure", "mac_ver": ("", ("", "", ""), ""),
                     "win32_ver": ("", "", "", "")}
        for k in self.plat:
            self.mp.setattr(env.platform, k, lambda k=k: self.plat[k])
        self.files: dict[str, str] = {
            # default distro so os_version is keyed; the os_version case bumps VERSION_ID
            "/etc/os-release": 'ID=ubuntu\nVERSION_ID="24.04"\n',
        }
        self.mp.setattr(env, "_read", lambda path: self.files.get(path))
        for name in ("RCO_TESTS_LEG", "RCO_MATRIX_FLAG", env.IMAGE_VAR, "container", "JAVA_HOME", *self.vars,
                     *(k for k in os.environ if k.startswith("ORG_GRADLE_PROJECT_"))):
            self.mp.delenv(name, raising=False)
        self.mp.setenv("GRADLE_USER_HOME", os.devnull)  # no gradle.properties or init.d of this machine's


def lock_name(lang: str) -> str:
    """The lock file the lock case commits (Python keys no lock: its probe lists the set)."""
    te = pick(lang).test_env
    return te.locks[0] if te.locks else "uv.lock"


def fixture(tmp_path: Path, lang: str, lock: bool) -> tuple[Path, str, str]:
    repo = tmp_path / lang
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    c0 = write(repo, {"README.md": "x\n"}, "base")
    files = {TEST_FILE.get(lang) or SOURCE_FILE[lang]: "x\n"}
    if lock:
        files[lock_name(lang)] = "v1\n"
    (repo / "rco.toml").write_text('[tests.env]\nadd = ["env:RCO_MATRIX_FLAG"]\n')
    c1 = write(repo, files, "add the test")
    return repo, c0, c1


def check(repo: Path, base: str, head: str, rec: str, *, skips: bool) -> passed.Passed:
    r = affected(repo, base, head, passed=[rec])
    if skips:
        assert r.passed.mode == "skip" and r.select == "none", r.passed
    else:
        assert r.passed.mode != "skip", r.passed
        if head in TESTED:
            assert r.select != "none", r.passed
    return r.passed


TESTED: set[str] = set()


@pytest.mark.parametrize(("lang", "case"), MATRIX, ids=[f"{lg}-{c}" for lg, c in MATRIX])
def test_matrix(tmp_path, monkeypatch, lang, case):
    w = World(monkeypatch, lang)
    te = pick(lang).test_env if lang in TEST_FILE else None
    locked = case == "lock_in_tree" or (case != "installed_set" and bool(te and te.locks))
    repo, c0, c1 = fixture(tmp_path, lang, locked)
    if lang in TEST_FILE:
        TESTED.add(c1)
    if case == "undetectable" and not w.runtime:
        (repo / "rco.toml").write_text('[tests.env]\nadd = ["cmd:rco-matrix-missing-probe"]\n')
    if case == "installed_set" and lang in RESOLVED:  # no lock: the build tool resolves the set
        manifest, outs = RESOLVED[lang]
        c1 = write(repo, manifest, "the build manifest")
        w.out.update(outs)
        if lang == "swift":
            (repo / "Package.resolved").write_text(SWIFT_PINS % "a1")  # what `swift package resolve` writes
    if case == "installed_set" and lang in ON_DISK:
        (repo / ON_DISK[lang]).parent.mkdir(parents=True)
        (repo / ON_DISK[lang]).write_text('{"name": "dep", "version": "1.0.0"}')
    before = env.detect(repo, c1)
    rec = passed.record(repo, c1, before)
    if case == "same_env_skips":
        assert before.digest is not None
        check(repo, c0, c1, rec.name(), skips=True)
        return
    if case == "lock_in_tree":
        c2 = write(repo, {lock_name(lang): "v2\n"}, "lock bump")
        after = passed.record(repo, c2, env.detect(repo, c2))
        assert after.tree != rec.tree  # the tree keys a committed lock
        r = affected(repo, c1, c2, passed=[rec.name()])
        assert r.passed.mode != "skip" and r.select == "all", r.passed
        return
    if case == "runtime_var":
        for var in w.vars:  # each default variable, alone, changes the key
            var = var.replace("*", "X")  # a pattern (env:CARGO_PROFILE_*), by one name it matches
            monkeypatch.setenv(var, "1")
            after = env.detect(repo, c1)
            assert before.digest is not None and after.digest not in (None, before.digest), var
            assert check(repo, c0, c1, rec.name(), skips=False).mode == "full"
            monkeypatch.delenv(var)
        return
    if case == "undetectable":
        if w.runtime:
            del w.out[w.runtime[0]]
        else:
            before = None  # the missing probe was there from the start
        now = env.detect(repo, c1)
        assert now.digest is None and passed.record(repo, c1, now).env == env.NONE
        p = check(repo, c0, c1, rec.name(), skips=False)
        assert p.mode == "full" and p.env is None
        return
    if case == "runtime":
        w.out[w.runtime[0]] = b"v2 " + w.runtime[0].encode()
    elif case == "implementation":
        w.out[w.runtime[0]] = IMPLEMENTATION[lang]
    elif case in ("os", "arch", "libc"):
        key = {"os": "system", "arch": "machine", "libc": "libc_ver"}[case]
        w.plat[key] = {"system": "Darwin", "machine": "arm64", "libc_ver": ("", "")}[key]
    elif case == "os_version":
        w.files["/etc/os-release"] = 'ID=ubuntu\nVERSION_ID="22.04"\n'  # a runner image upgrade under one label
    elif case == "container":
        w.files["/.dockerenv"] = ""  # the same tree, now run inside an image
        monkeypatch.setenv(env.IMAGE_VAR, IMAGE)
    elif case == "installed_set" and lang in RESOLVED:
        w.out[f"{MVN} -B -ntp dependency:list"] = MAVEN_LIST.replace(b"1.0:test", b"1.1:test")  # a range moved
        w.out["dotnet list Foo.csproj package --include-transitive --format json"] = DOTNET_LIST.replace(
            b'"1.0.0"', b'"1.1.0"')  # a floating version moved
        if lang == "swift":
            (repo / "Package.resolved").write_text(SWIFT_PINS % "b2")  # a branch moved
    elif case == "installed_set":
        if lang in ON_DISK:
            (repo / ON_DISK[lang]).write_text('{"name": "dep", "version": "1.1.0"}')
        elif not w.installed and lang != "python":
            # no lock in the tree and no probe for the resolved set: not detected, runs
            assert before.digest is None
            check(repo, c0, c1, rec.name(), skips=False)
            return
        if lang not in ON_DISK:
            target = w.installed[0] if w.installed else w.runtime[0]
            w.out[target] += b" x==2"
    elif case == "matrix_leg":
        monkeypatch.setenv("RCO_TESTS_LEG", '{"python-version": "3.13"}')
    elif case == "env_var":
        monkeypatch.setenv("RCO_MATRIX_FLAG", "on")
    after = env.detect(repo, c1)
    assert before.digest is not None and after.digest is not None
    assert after.digest != before.digest, case
    p = check(repo, c0, c1, rec.name(), skips=False)
    assert p.mode == "full", p


def test_x_reply_python_311_pass_does_not_skip_on_313(tmp_path, monkeypatch):
    """The named regression from the X reply: a matrix runs 3.11 and 3.13 on one tree."""
    w = World(monkeypatch, "python")
    repo, c0, c1 = fixture(tmp_path, "python", False)
    TESTED.add(c1)
    w.out[w.runtime[0]] = b"cpython 3.11.9\n['pytest==9.2.0']"
    rec311 = passed.record(repo, c1)
    check(repo, c0, c1, rec311.name(), skips=True)
    w.out[w.runtime[0]] = b"cpython 3.13.5\n['pytest==9.2.0']"
    check(repo, c0, c1, rec311.name(), skips=False)


def _tree(tmp_path, files: dict[str, str]) -> tuple[Path, str]:
    repo = tmp_path / "r"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    return repo, write(repo, files, "tree")


GRADLE_MULTI = {"settings.gradle": "include 'app', 'lib'\n", "build.gradle": "\n", "gradle.lockfile": "empty=\n",
                "app/build.gradle": "\n", "app/src/test/java/AppTest.java": "class AppTest {}\n",
                "lib/src/main/java/L.java": "class L {}\n"}  # lib: configured from the root, no build file


@pytest.mark.parametrize(("locked", "keyed"), [
    (("gradle.lockfile",), False),  # the root's lock does not stand in for app/ and lib/
    (("gradle.lockfile", "app/gradle.lockfile"), False),  # lib/ has no build file but is a project
    (("gradle.lockfile", "app/gradle.lockfile", "lib/gradle.lockfile"), True),
])
def test_gradle_keys_the_set_only_with_a_lock_in_every_project(tmp_path, monkeypatch, locked, keyed):
    World(monkeypatch, "java")
    files = {k: v for k, v in GRADLE_MULTI.items() if k != "gradle.lockfile"}
    repo, c = _tree(tmp_path, {**files, **{p: "empty=\n" for p in locked}})
    lock = {x.name: x.sha for x in env.detect(repo, c).components}["lock:java"]
    assert (lock is not None) == keyed  # unlocked Gradle has no resolved-set probe: runs


GRADLE_V5 = {"settings.gradle": "include 'app', 'lib'\n", "build.gradle": "\n", "app/build.gradle": "\n",
             "app/src/test/java/ATest.java": "class ATest {}\n", "lib/build.gradle": "\n",
             "lib/src/main/java/L.java": "class L {}\n"}


@pytest.mark.parametrize(("case", "locked", "mode"), [
    ("V5a", ("gradle.lockfile",), "full"),  # root locked, app/ and lib/ not: envnone, runs
    ("V5c", ("lib/gradle.lockfile",), "full"),  # only lib/ locked: envnone, runs
    ("V5b", ("gradle.lockfile", "app/gradle.lockfile", "lib/gradle.lockfile"), "skip"),  # every project
])
def test_envcheck_v5_unlocked_gradle_runs_and_fully_locked_skips(tmp_path, monkeypatch, case, locked, mode):
    """Card 1441 pins the 0.2.0 after table (/workspace/bui70/notes/after.md): Gradle
    without a lock in every project is not detected and runs; every project locked skips."""
    World(monkeypatch, "java")
    repo, c = _tree(tmp_path, {**GRADLE_V5, **{p: "empty=\n" for p in locked}})
    rec = passed.record(repo, c)
    assert (rec.env == env.NONE) == (mode == "full"), case
    assert affected(repo, c, c, passed=[rec.name()]).passed.mode == mode, case


def test_envcheck_v6_a_maven_snapshot_from_outside_runs(tmp_path, monkeypatch):
    """Card 1441: a SNAPSHOT from outside the build can change bytes under one version."""
    w = World(monkeypatch, "java")
    repo, c = _tree(tmp_path, {"pom.xml": "<project/>\n", "src/test/java/ATest.java": "class ATest {}\n"})
    w.out.update({f"{MVN} -B --version": b"Apache Maven 3.9.9", f"{MVN} -B -ntp dependency:list":
                  b"[INFO] --- dependency:3.7.0:list (default-cli) @ app ---\n"
                  b"[INFO]    org.example:lib:jar:1.0-SNAPSHOT:test\n"})
    rec = passed.record(repo, c)
    assert rec.env == env.NONE
    assert affected(repo, c, c, passed=[rec.name()]).passed.mode == "full"


def test_envcheck_c4_a_second_dotnet_runtime_with_the_same_sdk_runs(tmp_path, monkeypatch):
    """Card 1441 keeps C4: a runtime a test host can roll forward onto moves the digest."""
    w = World(monkeypatch, "csharp")
    repo, c = _tree(tmp_path, {"Foo.csproj": "<Project/>\n", "packages.lock.json": "{}\n",
                               "tests/FooTests.cs": "class FooTests {}\n"})
    w.out["dotnet --list-runtimes"] = b"Microsoft.NETCore.App 8.0.12 [/usr/share/dotnet/shared/Microsoft.NETCore.App]\n"
    rec = passed.record(repo, c)
    assert rec.env != env.NONE and affected(repo, c, c, passed=[rec.name()]).passed.mode == "skip"
    w.out["dotnet --list-runtimes"] += b"Microsoft.NETCore.App 9.0.0 [/usr/share/dotnet/shared/Microsoft.NETCore.App]\n"
    assert affected(repo, c, c, passed=[rec.name()]).passed.mode == "full"


@pytest.mark.parametrize(("locked", "keyed"), [
    (("packages.lock.json",), False),  # a root lock with the projects below it
    (("src/App/packages.lock.json",), False),  # one project's lock
    (("src/App/packages.lock.json", "tests/App.Tests/packages.lock.json"), True),
])
def test_nuget_keys_the_set_only_with_a_lock_in_every_project(tmp_path, monkeypatch, locked, keyed):
    w = World(monkeypatch, "csharp")
    files = {"src/App/App.csproj": "<Project/>\n", "tests/App.Tests/App.Tests.csproj": "<Project/>\n",
             "tests/App.Tests/AppTests.cs": "class AppTests {}\n"}
    repo, c = _tree(tmp_path, {**files, **{p: "{}\n" for p in locked}})
    lock = {x.name: x.sha for x in env.detect(repo, c).components}["lock:csharp"]
    assert (lock is not None) == keyed  # the restore commands are not faked here: not detected
    for proj in ("src/App/App.csproj", "tests/App.Tests/App.Tests.csproj"):  # restored: detected
        w.out[f"dotnet restore {proj}"] = b""
        w.out[f"dotnet list {proj} package --include-transitive --format json"] = DOTNET_LIST
    assert {x.name: x.sha for x in env.detect(repo, c).components}["lock:csharp"] is not None


def test_java_home_jdk_and_gradle_project_properties_change_the_digest(tmp_path, monkeypatch):
    """Gradle and Maven start JAVA_HOME's JDK, not PATH's; ORG_GRADLE_PROJECT_* and the
    Gradle user home's gradle.properties and init.d scripts set project properties."""
    w = World(monkeypatch, "java")
    repo, c0, c1 = fixture(tmp_path, "java", True)
    TESTED.add(c1)
    rec = passed.record(repo, c1)
    jdk = str(tmp_path / "jdk17")
    monkeypatch.setenv("JAVA_HOME", jdk)
    java = " ".join([os.path.join(jdk, "bin", "java"), "-version"])
    assert env.detect(repo, c1).digest is None  # a JAVA_HOME rco cannot run: not detected
    w.out[java] = b'openjdk version "17.0.12"'
    on17 = env.detect(repo, c1).digest
    assert on17 not in (None, rec.env)
    check(repo, c0, c1, rec.name(), skips=False)
    monkeypatch.delenv("JAVA_HOME")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_profile", "ci")
    assert env.detect(repo, c1).digest not in (None, rec.env)
    check(repo, c0, c1, rec.name(), skips=False)
    monkeypatch.delenv("ORG_GRADLE_PROJECT_profile")
    home = tmp_path / "gradle-home"
    (home / "init.d").mkdir(parents=True)
    monkeypatch.setenv("GRADLE_USER_HOME", str(home))
    assert env.detect(repo, c1).digest == rec.env  # an empty Gradle user home is the same
    (home / "gradle.properties").write_text("profile=ci\n")
    with_props = env.detect(repo, c1).digest
    assert with_props not in (None, rec.env)
    (home / "init.d" / "ci.gradle").write_text("allprojects { }\n")
    assert env.detect(repo, c1).digest not in (None, rec.env, with_props)


@pytest.mark.parametrize(("listed", "detected"), [
    (b"[INFO] --- dependency:3.7.0:list (default-cli) @ app ---\n[INFO]    org.example:lib:jar:1.0-SNAPSHOT:test\n",
     False),  # a SNAPSHOT from outside the build: its bytes change under one version
    (b"[INFO] --- dependency:3.7.0:list (default-cli) @ core ---\n[INFO]    none\n"
     b"[INFO] --- dependency:3.7.0:list (default-cli) @ app ---\n[INFO]    org.example:core:jar:1.0-SNAPSHOT:compile\n",
     True),  # a module of this build: the tree keys it
    (b"[INFO] BUILD FAILURE\n", False),  # no list to read
])
def test_maven_snapshots_from_outside_the_build_are_not_detected(tmp_path, monkeypatch, listed, detected):
    w = World(monkeypatch, "java")
    repo, c = _tree(tmp_path, {"pom.xml": "<project/>\n", "src/test/java/ATest.java": "class ATest {}\n"})
    w.out.update({f"{MVN} -B --version": b"Apache Maven 3.9.9", f"{MVN} -B -ntp dependency:list": listed})
    assert (env.detect(repo, c).digest is not None) == detected


def test_maven_without_mvn_and_unlocked_gradle_are_not_detected(tmp_path, monkeypatch):
    World(monkeypatch, "java")
    repo, c = _tree(tmp_path, {"pom.xml": "<project/>\n", "src/test/java/ATest.java": "class ATest {}\n"})
    assert env.detect(repo, c).undetected == ("lock:java",)  # no mvn: the faked runner has none
    repo2, c2 = _tree(tmp_path / "g", {"build.gradle": "\n", "src/test/java/ATest.java": "class ATest {}\n"})
    assert env.detect(repo2, c2).undetected == ("lock:java",)


def test_java_and_kotlin_read_the_jvm_set_once(tmp_path, monkeypatch):
    World(monkeypatch, "kotlin")
    names = env.default_components(["pom.xml", "src/main/java/A.java", "src/test/kotlin/KTest.kt"])
    assert [n for n in names if n.startswith("lock:")] == ["lock:java"]
    assert names.count("probe:java") == 1


def test_dotnet_list_problems_and_old_sdks_are_not_detected(tmp_path, monkeypatch):
    w = World(monkeypatch, "csharp")
    repo, c = _tree(tmp_path, {"Foo.csproj": "<Project/>\n", "tests/FooTests.cs": "class FooTests {}\n"})
    lister = "dotnet list Foo.csproj package --include-transitive --format json"
    w.out["dotnet restore Foo.csproj"] = b""
    w.out[lister] = b'{"version": 1, "problems": [{"level": "error", "text": "No assets file"}], "projects": []}'
    assert env.detect(repo, c).digest is None
    del w.out[lister]  # an SDK before 7.0.200 has no --format json: the command fails
    assert env.detect(repo, c).digest is None


@pytest.mark.parametrize(("resolved_file", "deps", "detected"), [
    (None, b'{"dependencies": []}', True),  # no dependency: nothing to pin
    (None, b'{"dependencies": [{"identity": "dep"}]}', False),  # dependencies but no pins written
    ('{"object": {"pins": [{"package": "dep", "state": {"revision": "a1"}}]}, "version": 1}', b"", True),
])
def test_swift_pins_from_the_resolve(tmp_path, monkeypatch, resolved_file, deps, detected):
    w = World(monkeypatch, "swift")
    repo, c = _tree(tmp_path, {"Package.swift": "// swift-tools-version:5.9\n", "Tests/ATests/ATests.swift": "\n"})
    w.out["swift package resolve"] = b""
    w.out["swift package show-dependencies --format json"] = deps
    if resolved_file:
        (repo / "Package.resolved").write_text(resolved_file)
    assert (env.detect(repo, c).digest is not None) == detected


# probe:docker (rco.lang.docker.env): the base images a container run can come from
DIGEST_1, DIGEST_2 = "sha256:" + "a" * 64, "sha256:" + "b" * 64


def _docker_repo(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str, str]:
    repo = tmp_path / "docker"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    c0 = write(repo, {"README.md": "x\n"}, "base")
    c1 = write(repo, {"bin/run.sh": "x\n", **files}, "add")  # no other language's probe
    return repo, c0, c1


def _in_container(w: World, monkeypatch) -> None:
    w.files["/.dockerenv"] = ""
    monkeypatch.setenv(env.IMAGE_VAR, IMAGE)


def test_docker_base_image_bump_under_a_tag_does_not_skip(tmp_path, monkeypatch):
    """The same tree and the same `FROM python:3.12`, but the tag now names a new image."""
    w = World(monkeypatch, "docker")
    _in_container(w, monkeypatch)
    repo, c0, c1 = _docker_repo(tmp_path, {"Dockerfile": "ARG PY=3.12\nFROM python:${PY}-slim AS app\n"
                                                         "FROM app AS test\n"})
    w.out["crane digest python:3.12-slim"] = DIGEST_1.encode() + b"\n"
    before = env.detect(repo, c1)
    assert before.digest is not None
    rec = passed.record(repo, c1, before)
    check(repo, c0, c1, rec.name(), skips=True)
    w.out["crane digest python:3.12-slim"] = DIGEST_2.encode() + b"\n"
    assert env.detect(repo, c1).digest not in (None, before.digest)
    assert check(repo, c0, c1, rec.name(), skips=False).mode == "full"


def test_docker_tag_with_no_resolver_is_not_detected_and_runs(tmp_path, monkeypatch):
    w = World(monkeypatch, "docker")
    _in_container(w, monkeypatch)
    repo, c0, c1 = _docker_repo(tmp_path, {"Dockerfile": "FROM python:3.12-slim\n"})
    now = env.detect(repo, c1)
    assert now.digest is None and "probe:docker" in now.undetected
    p = check(repo, c0, c1, passed.record(repo, c1, now).name(), skips=False)
    assert p.mode == "full"


def test_docker_resolvers_in_order_skopeo_then_buildx(tmp_path, monkeypatch):
    w = World(monkeypatch, "docker")
    _in_container(w, monkeypatch)
    repo, _c0, c1 = _docker_repo(tmp_path, {"Containerfile": "FROM alpine:3\n"})
    w.out["docker buildx imagetools inspect alpine:3"] = b"Name: alpine:3\nDigest: " + DIGEST_1.encode()
    by_buildx = env.detect(repo, c1).digest
    w.out["skopeo inspect --format {{.Digest}} docker://alpine:3"] = DIGEST_2.encode()
    by_skopeo = env.detect(repo, c1).digest
    assert None not in (by_buildx, by_skopeo) and by_buildx != by_skopeo  # skopeo answers first


def test_docker_pinned_from_needs_no_tool_and_compose_images_count(tmp_path, monkeypatch):
    w = World(monkeypatch, "docker")
    _in_container(w, monkeypatch)
    pinned = f"FROM python:3.12@{DIGEST_1}\n"
    compose = ("services:\n  app:\n    build: .\n    image: myapp\n"
               f"  db:\n    image: postgres:16@{DIGEST_1}\n")
    repo, c0, c1 = _docker_repo(tmp_path, {"Dockerfile": pinned, "compose.yaml": compose,
                                            "tests/fixtures/Dockerfile": "FROM untagged-fixture\n"})
    before = env.detect(repo, c1)
    assert before.digest is not None  # no resolver ran: myapp builds, the fixture does not count
    rec = passed.record(repo, c1, before)
    check(repo, c0, c1, rec.name(), skips=True)
    c2 = write(repo, {"compose.yaml": compose.replace(f"postgres:16@{DIGEST_1}", "postgres:16")}, "unpin")
    assert env.detect(repo, c2).digest is None  # a service image by tag, no resolver: runs


def test_docker_outside_a_container_keeps_the_run_detected(tmp_path, monkeypatch):
    """A deploy Dockerfile on a plain runner: no resolver, and the pass record still skips."""
    World(monkeypatch, "docker")
    repo, c0, c1 = _docker_repo(tmp_path, {"Dockerfile": "FROM python:3.12-slim\n"})
    before = env.detect(repo, c1)
    assert before.digest is not None and "probe:docker" in env.components(repo, ["Dockerfile"])
    check(repo, c0, c1, passed.record(repo, c1, before).name(), skips=True)


def test_docker_unfilled_variable_is_not_detected(tmp_path, monkeypatch):
    w = World(monkeypatch, "docker")
    _in_container(w, monkeypatch)
    repo, _c0, c1 = _docker_repo(tmp_path, {"Dockerfile": "ARG BASE\nFROM ${BASE}\n"})
    w.out["crane digest ${BASE}"] = DIGEST_1.encode()
    assert env.detect(repo, c1).digest is None


CI_COMPOSE = {".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      - run: docker compose run tests\n"}
ENGINE, COMPOSE_V = "docker version --format {{.Server.Version}}", "docker compose version --short"


def test_docker_ci_that_runs_the_tests_in_compose_keys_images_outside_a_container(tmp_path, monkeypatch):
    """A plain runner whose CI runs the tests with `docker compose run`: a base image bump under
    the same tag, or a new engine or Compose version, does not skip (card 1430)."""
    w = World(monkeypatch, "docker")
    repo, c0, c1 = _docker_repo(tmp_path, {"Dockerfile": "FROM python:3.12-slim\n",
                                            "compose.yaml": "services:\n  tests:\n    build: .\n", **CI_COMPOSE})
    w.out.update({"crane digest python:3.12-slim": DIGEST_1.encode(), ENGINE: b"27.3.1\n", COMPOSE_V: b"2.29.7\n"})
    before = env.detect(repo, c1)
    assert before.digest is not None
    rec = passed.record(repo, c1, before)
    check(repo, c0, c1, rec.name(), skips=True)
    for key, new in (("crane digest python:3.12-slim", DIGEST_2.encode()), (ENGINE, b"28.0.0\n"),
                     (COMPOSE_V, b"2.30.0\n")):
        old = w.out[key]
        w.out[key] = new
        assert env.detect(repo, c1).digest not in (None, before.digest), key
        assert check(repo, c0, c1, rec.name(), skips=False).mode == "full"
        w.out[key] = old


def test_docker_tests_in_containers_without_an_engine_are_not_detected(tmp_path, monkeypatch):
    w = World(monkeypatch, "docker")
    repo, _c0, c1 = _docker_repo(tmp_path, {"Dockerfile": f"FROM python:3.12@{DIGEST_1}\n", **CI_COMPOSE})
    assert env.detect(repo, c1).digest is None  # no docker on PATH: runs
    w.out[ENGINE] = b"27.3.1\n"
    assert env.detect(repo, c1).digest is not None  # no Compose file: the Compose version is not read


def test_docs_matrix_matches():
    """The matrix table in docs/guide/test-environments.md: one row per shipped
    language, one column per case, `yes` where APPLIES says so, `n/a` elsewhere."""
    text = (ROOT / "docs/guide/test-environments.md").read_text(encoding="utf-8")
    section = text.split("## Language matrix", 1)[1]
    header = re.search(r"^\| Language \|(.*)\|$", section, re.M)
    cols = [c.strip().strip("`") for c in header.group(1).split("|")]
    assert cols == list(CASES)
    rows = {m.group(1): [c.strip() for c in m.group(2).split("|")]
            for m in re.finditer(r"^\| `(\w+)` \|(.*)\|$", section, re.M)}
    assert sorted(rows) == SHIPPED
    for lang, cells in rows.items():
        for case, cell in zip(CASES, cells):
            want = "yes" if case in APPLIES[lang] else "n/a"
            assert cell.split(" ")[0] == want, (lang, case, cell)


# What the card 1422 env check (envcheck R1, R2, G1) saw change Rust and Go
# test results with the digest unchanged, pinned by name (card 1433), so
# dropping one from the registry fails here instead of dropping its case.
PINNED = {
    "rust": ("env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS", "env:RUSTDOCFLAGS",
             "env:CARGO_PROFILE_TEST_OPT_LEVEL", "env:CARGO_PROFILE_DEV_DEBUG_ASSERTIONS",
             "env:CARGO_BUILD_TARGET", "env:RUSTC", "env:RUSTC_WRAPPER", "env:RUSTC_BOOTSTRAP",
             "env:RUSTUP_TOOLCHAIN", "env:RUSTFLAGS", "env:CARGO_ENCODED_RUSTFLAGS", "probe:rust",
             "lock:rust"),
    "go": ("env:GODEBUG", "go env CGO_CFLAGS", "go env CGO_LDFLAGS", "go env GOFLAGS", "lock:go"),
    "python": ("env:TZ", "env:LC_ALL", "env:LANG"),
}


@pytest.mark.parametrize("lang", sorted(PINNED))
def test_the_variables_the_env_check_found_are_in_the_defaults(lang):
    import fnmatch
    names = env.default_components([TEST_FILE[lang]])
    for want in PINNED[lang]:
        if want.startswith("go env "):
            assert any(c.startswith("cmd:go env ") and want.split()[-1] in c.split() for c in names), want
        elif want.startswith("env:"):
            assert any(c.startswith("env:") and fnmatch.fnmatchcase(want[4:], c[4:]) for c in names), want
        else:
            assert want in names, want
    if lang == "rust":
        assert "cmd:cargo metadata --format-version 1 --quiet" in pick("rust").test_env.installed


def test_a_cargo_config_outside_the_tree_does_not_skip(tmp_path, monkeypatch):
    """envcheck R2: rustflags in $CARGO_HOME/config.toml, the tree unchanged."""
    World(monkeypatch, "rust")
    home = tmp_path / "cargo-home"
    home.mkdir()
    monkeypatch.setenv("CARGO_HOME", str(home))
    repo, c0, c1 = fixture(tmp_path, "rust", True)
    TESTED.add(c1)
    before = env.detect(repo, c1)
    rec = passed.record(repo, c1, before)
    check(repo, c0, c1, rec.name(), skips=True)
    (home / "config.toml").write_text('[build]\nrustflags = ["--cfg", "foo"]\n')
    after = env.detect(repo, c1)
    moved = [a.name for a, b in zip(before.components, after.components) if a.sha != b.sha]
    assert moved == ["probe:rust"], moved
    check(repo, c0, c1, rec.name(), skips=False)


# The default inventory, written out here and not read from the registry (card 1422,
# Validator's fold finding): every case above is built from the registry's own list,
# so dropping a component also dropped its case. These tables are the guard. Each
# entry must still be in the defaults; an entry the registry adds does not fail here.
# A `cmd:` entry matches a component with more arguments after it (the go env list).
INVENTORY = {
    "csharp": ("cmd:dotnet --version", "cmd:dotnet --list-runtimes", "env:DOTNET_ROLL_FORWARD",
               "env:DOTNET_ROLL_FORWARD_TO_PRERELEASE", "env:DOTNET_ENVIRONMENT",
               "env:ASPNETCORE_ENVIRONMENT", "env:DOTNET_SYSTEM_GLOBALIZATION_INVARIANT",
               "env:DOTNET_SYSTEM_GLOBALIZATION_PREDEFINED_CULTURES_ONLY", "probe:csharp", "env:Configuration",
               "env:Platform", "env:TargetFramework", "env:RuntimeIdentifier", "lock:csharp"),
    "c": ("cmd:cc --version", "cmd:c++ --version", "env:CC", "env:CXX", "env:CFLAGS", "env:CXXFLAGS",
          "env:CPPFLAGS", "env:LDFLAGS", "env:CPATH", "env:C_INCLUDE_PATH", "env:CPLUS_INCLUDE_PATH",
          "env:LIBRARY_PATH", "env:LD_LIBRARY_PATH", "env:PKG_CONFIG_PATH", "env:CMAKE_BUILD_TYPE",
          "env:CMAKE_GENERATOR", "env:CMAKE_TOOLCHAIN_FILE", "env:CMAKE_PREFIX_PATH",
          "env:PKG_CONFIG_LIBDIR", "env:DEVELOPER_DIR", "env:SDKROOT", "probe:c", "lock:c"),
    "cobol": ("cmd:cobc --version", "env:COB_COPY_DIR", "env:COBCPY", "env:COB_LIBRARY_PATH",
              "env:COB_CFLAGS", "env:COB_LDFLAGS", "env:COB_LIBS", "env:COB_CONFIG_DIR",
              "env:COB_PRE_LOAD"),
    "docker": ("probe:docker",),
    "go": ("cmd:go version", "cmd:go env", "env:GODEBUG", "env:GOWORK", "lock:go"),
    "java": ("cmd:java -version", "probe:java", "env:GRADLE_OPTS", "env:ORG_GRADLE_PROJECT_*",
             "env:MAVEN_OPTS", "env:MAVEN_ARGS", "lock:java"),
    "js": ("probe:js", "env:NODE_OPTIONS", "env:NODE_ENV", "env:NODE_PATH", "lock:js"),
    "kotlin": ("cmd:java -version", "probe:java", "env:GRADLE_OPTS", "env:ORG_GRADLE_PROJECT_*",
               "env:MAVEN_OPTS", "env:MAVEN_ARGS", "lock:kotlin"),
    "php": ("cmd:php -v", "cmd:php -m", "cmd:php -r", "env:PHP_INI_SCAN_DIR", "env:PHPRC",
            "env:XDEBUG_MODE", "env:XDEBUG_CONFIG", "lock:php"),
    "proto": ("probe:proto", "env:PROTOC", "env:PROTOC_INCLUDE"),
    "python": ("probe:python", "env:PYTHONHASHSEED", "env:PYTHONOPTIMIZE", "env:PYTHONPATH",
               "env:PYTEST_ADDOPTS"),
    "ruby": ("cmd:ruby -v", "probe:ruby", "env:RUBYOPT", "env:RUBYLIB", "env:GEM_HOME", "env:GEM_PATH",
             "env:BUNDLE_WITHOUT", "env:BUNDLE_WITH", "env:BUNDLE_PATH", "env:BUNDLE_GEMFILE", "env:BUNDLE_*",
             "lock:ruby"),
    "rust": ("cmd:rustc -vV", "env:RUSTFLAGS", "env:CARGO_ENCODED_RUSTFLAGS", "env:CARGO_BUILD_RUSTFLAGS",
             "env:RUSTDOCFLAGS", "env:CARGO_ENCODED_RUSTDOCFLAGS", "env:CARGO_BUILD_RUSTDOCFLAGS",
             "env:CARGO_BUILD_TARGET", "env:CARGO_BUILD_RUSTC", "env:CARGO_BUILD_RUSTC_WRAPPER",
             "env:CARGO_BUILD_RUSTC_WORKSPACE_WRAPPER", "env:RUSTC", "env:RUSTC_WRAPPER",
             "env:RUSTC_WORKSPACE_WRAPPER", "env:RUSTC_BOOTSTRAP", "env:RUSTUP_TOOLCHAIN",
             "env:CARGO_TARGET_*_*", "env:CARGO_PROFILE_*", "env:CARGO_UNSTABLE_*", "probe:rust", "lock:rust"),
    "swift": ("cmd:swift --version", "probe:swift", "env:DEVELOPER_DIR", "env:SDKROOT", "lock:swift"),
    "terraform": ("cmd:terraform version -json", "probe:terraform", "env:TF_CLI_ARGS",
                  "env:TF_CLI_ARGS_*", "env:TF_VAR_*", "env:TF_WORKSPACE", "env:TF_CLI_CONFIG_FILE",
                  "lock:terraform"),
}
INVENTORY_COMMON = ("os", "arch", "libc", "os_version", "container", "env:RCO_TESTS_LEG", "env:TZ",
                    "env:LC_ALL", "env:LANG")
# the lock file names that key the resolved set from the tree, and the installed-set
# probes a language reads when none is in the tree: a command line, or a function (`fn`)
INVENTORY_LOCKS = {
    "c": ("conan.lock", "vcpkg-lock.json"),
    "csharp": ("packages.lock.json",), "go": ("go.sum",), "java": ("gradle.lockfile",), "kotlin": ("gradle.lockfile",),
    "js": ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb",
           "deno.lock"),
    "php": ("composer.lock",), "ruby": ("Gemfile.lock",), "rust": ("Cargo.lock",), "swift": ("Package.resolved",),
    "terraform": (".terraform.lock.hcl",),
}
INVENTORY_INSTALLED = {
    "csharp": "fn", "go": "fn", "java": "fn", "kotlin": "fn", "js": "fn",
    "php": "cmd:composer show --no-interaction", "ruby": "fn",
    "rust": "cmd:cargo metadata --format-version 1 --quiet", "swift": "fn",
}


def _in_defaults(want: str, names) -> bool:
    return any(c == want or (want.startswith("cmd:") and c.startswith(want + " ")) for c in names)


@pytest.mark.parametrize("lang", sorted(INVENTORY))
def test_each_default_component_is_pinned_by_name(lang):
    names = env.default_components([TEST_FILE.get(lang) or SOURCE_FILE[lang]])
    missing = [w for w in INVENTORY[lang] if not _in_defaults(w, names)]
    assert not missing, f"{lang}: dropped from the defaults: {missing}"
    te = pick(lang).test_env
    assert set(INVENTORY_LOCKS.get(lang, ())) <= set(te.locks), f"{lang}: lock files dropped"
    want = INVENTORY_INSTALLED.get(lang)
    if want == "fn":
        assert te.installed_probe is not None, f"{lang}: installed-set probe dropped"
    elif want:
        assert want in te.installed, f"{lang}: installed probe {want} dropped"


def test_each_common_component_is_pinned_by_name():
    missing = [w for w in INVENTORY_COMMON if w not in env.COMMON]
    assert not missing, f"dropped from COMMON: {missing}"


def _fake_runner(monkeypatch, moved: dict[str, bytes], seen: list[str]):
    """Every command prints `v1 <argv>` unless `moved` names it; `seen` collects what ran."""
    def run(argv, cwd):
        line = " ".join(argv)
        seen.append(line)
        return moved.get(line, b"v1 " + line.encode())
    monkeypatch.setattr(env, "_run", run)


def _tree_of(tmp_path, lang: str, lock: str | None) -> tuple[Path, str]:
    repo = tmp_path / lang
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    files = {TEST_FILE[lang]: "x\n"}
    if lock:
        files[lock] = "v1\n"
    return repo, write(repo, files, "a test file")


# the plain command lines the digest must read, one at a time (a probe function's
# own commands are in test_env_js_ruby_php.py and test_envprobe.py)
RUNTIME_COMMANDS = {
    "csharp": ("cmd:dotnet --version", "cmd:dotnet --list-runtimes"), "go": ("cmd:go version", "cmd:go env"),
    "js": ("cmd:node --version",), "php": ("cmd:php -v", "cmd:php -m", "cmd:php -r"),
    "ruby": ("cmd:ruby -v",), "rust": ("cmd:rustc -vV",), "swift": ("cmd:swift --version",),
}
LOCK_OF = {"csharp": "packages.lock.json", "go": "go.sum", "js": "package-lock.json", "php": "composer.lock",
           "ruby": "Gemfile.lock", "rust": "Cargo.lock", "swift": "Package.resolved"}


@pytest.mark.parametrize(("lang", "want"), [(lg, c) for lg, cs in RUNTIME_COMMANDS.items() for c in cs],
                         ids=[f"{lg}-{c[4:]}" for lg, cs in RUNTIME_COMMANDS.items() for c in cs])
def test_each_runtime_command_alone_moves_the_digest(tmp_path, monkeypatch, lang, want):
    """Dropping `php -m` or `dotnet --list-runtimes` keeps every other component, so
    the digest stays put when only that tool's output changes: it must not."""
    repo, c1 = _tree_of(tmp_path, lang, LOCK_OF[lang])
    seen: list[str] = []
    _fake_runner(monkeypatch, {}, seen)
    before = env.detect(repo, c1)
    ran = [s for s in seen if s == want[4:] or s.startswith(want[4:] + " ")]
    assert ran, f"{lang}: `{want[4:]}` was never run"
    assert before.digest is not None, before.undetected
    for line in ran:
        _fake_runner(monkeypatch, {line: b"v2 changed"}, [])
        assert env.detect(repo, c1).digest not in (None, before.digest), line


@pytest.mark.parametrize(("lang", "want"), [
    ("go", "go list -m all"), ("php", "composer show --no-interaction"),
    ("rust", "cargo metadata --format-version 1 --quiet")])
def test_the_installed_probe_keys_a_tree_with_no_lock(tmp_path, monkeypatch, lang, want):
    """With no lock in the tree the resolved set comes from one command. With that
    command gone the tree is not detected and runs: safe, and the matrix case for it
    passes. So it is asserted here that the tree is detected and the command moves it."""
    repo, c1 = _tree_of(tmp_path, lang, None)
    seen: list[str] = []
    _fake_runner(monkeypatch, {}, seen)
    before = env.detect(repo, c1)
    assert want in seen, f"{lang}: `{want}` was never run"
    assert before.digest is not None, f"{lang}: no lock and no installed probe: {before.undetected}"
    _fake_runner(monkeypatch, {want: b"v2 changed"}, [])
    assert env.detect(repo, c1).digest not in (None, before.digest)
