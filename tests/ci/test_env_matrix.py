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

import re
import shlex
from pathlib import Path

import pytest

from rco.ci import env, passed
from rco.ci.affected import affected
from rco.registry import LANGUAGES, pick
from tests.ci.test_passed import git, write

ROOT = Path(__file__).resolve().parents[2]

CASES = ("same_env_skips", "runtime", "implementation", "runtime_var", "os", "arch", "libc",
         "os_version", "container", "lock_in_tree", "installed_set", "matrix_leg", "env_var", "undetectable")

# a test file rco recognizes for each language; css, sh and sql have none
TEST_FILE = {
    "csharp": "tests/FooTests.cs", "go": "foo_test.go", "java": "src/test/FooTest.java",
    "js": "src/foo.test.js", "kotlin": "src/test/FooTest.kt", "php": "tests/FooTest.php",
    "python": "tests/test_foo.py", "ruby": "spec/foo_spec.rb", "rust": "tests/foo.rs",
    "swift": "Tests/FooTests.swift",
}
# a probe function runs these commands (and no others) for the installed set
PROBE_RUNS = {"ruby": ["gem list"]}
# a probe function reads the installed set from disk: a file the installed_set case rewrites
ON_DISK = {"js": "node_modules/dep/package.json"}
SOURCE_FILE = {"css": "web/site.css", "sh": "bin/run.sh", "sql": "db/schema.sql"}
# the implementation shows in the runtime probe's output for these
IMPLEMENTATION = {"python": b"pypy 3.12.1 [PyPy 7.3.17]", "java": b"openjdk GraalVM 21",
                  "kotlin": b"openjdk GraalVM 21", "ruby": b"jruby 9.4.8",
                  "go": b"go version go1.22 gccgo (GCC) 14.1.0"}
SHIPPED = sorted({lang.name for lang in LANGUAGES}
                 | {p.name for p in (ROOT / "src/rco/lang").iterdir() if (p / "__init__.py").is_file()})
COMMON_CASES = {"same_env_skips", "os", "arch", "libc", "os_version", "container", "matrix_leg", "env_var",
                "undetectable"}
IMAGE = "registry.example/ci@sha256:" + "1" * 64


def _applies(lang: str) -> set[str]:
    te = pick(lang).test_env if lang in {x.name for x in LANGUAGES} else None
    if te is None or lang not in TEST_FILE:  # docker: its probe has its own cases below
        return set(COMMON_CASES)
    out = COMMON_CASES | {"runtime", "lock_in_tree", "installed_set"}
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
        self.runtime = [_argv(c) for c in te.runtime if not c.startswith("env:")] if te else []
        self.vars = _env_vars(te)
        self.installed = ([_argv(c) for c in te.installed] + PROBE_RUNS.get(lang, [])) if te else []
        self.out = {a: b"v1 " + a.encode() for a in (*self.runtime, *self.installed)}
        self.mp.setattr(env, "_run", lambda argv, cwd: self.out.get(_key(argv, self.out)))
        self.plat = {"system": "Linux", "machine": "x86_64", "libc_ver": ("glibc", "2.39"),
                     "release": "6.8.0-1017-azure", "mac_ver": ("", ("", "", ""), ""),
                     "win32_ver": ("", "", "", "")}
        for k in self.plat:
            self.mp.setattr(env.platform, k, lambda k=k: self.plat[k])
        self.files: dict[str, str] = {}  # host files the container check reads: none, not in one
        self.mp.setattr(env, "_read", lambda path: self.files.get(path))
        for name in ("RCO_TESTS_LEG", "RCO_MATRIX_FLAG", env.IMAGE_VAR, "container", *self.vars):
            self.mp.delenv(name, raising=False)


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
        w.plat["release"] = "6.11.0-1018-azure"  # a runner image upgrade under one label
    elif case == "container":
        w.files["/.dockerenv"] = ""  # the same tree, now run inside an image
        monkeypatch.setenv(env.IMAGE_VAR, IMAGE)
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
