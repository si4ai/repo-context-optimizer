"""The environment digest a pass record carries (rco.ci.env, card 1422).

The same git tree can pass on one runtime and fail on another, so a record
of a green tree only skips or narrows a run in the same environment. The
probes are faked here (`_run`, platform), so each case says exactly which
part of the environment moved.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

from rco.ci import env, passed
from rco.ci.affected import affected
from rco.core.output import UsageError
from rco.registry import LANGUAGES, pick as pick_lang
from tests.ci.test_passed import git, merge, pr_record, setup, write

ROOT = Path(__file__).resolve().parents[2]


def runtime(monkeypatch, outputs: dict[str, bytes | None]) -> None:
    """Fake cmd: probes by program name; a program not listed is missing."""
    monkeypatch.setattr(env, "_run", lambda argv, cwd: outputs.get(argv[0]))


PY311 = b"cpython 3.11.9 (main) [GCC 13.2.0]\n['pytest==9.2.0']\n"
PY313 = b"cpython 3.13.5 (main) [GCC 13.2.0]\n['pytest==9.2.0']\n"


def pick(repo: Path, base: str, head: str, records: list[str]):
    r = affected(repo, base, head, passed=records)
    return r.select, r.tests, r.passed.mode, r.passed.env


def test_x_reply_a_python_311_pass_never_skips_the_same_tree_on_313(tmp_path, monkeypatch):
    # The question on the RCO post: a matrix runs 3.11 and 3.13 on one tree.
    # A green 3.11 leg must not let the 3.13 leg skip (rco 0.1.9 did: tree only).
    repo, s = setup(tmp_path)
    queue = merge(repo, s["b0"], s["h2"])
    runtime(monkeypatch, {"python": PY311})
    rec311 = passed.record(repo, queue).name()
    assert pick(repo, s["b0"], queue, [rec311])[:3] == ("none", (), "skip")
    runtime(monkeypatch, {"python": PY313})
    select, tests, mode, digest = pick(repo, s["b0"], queue, [rec311])
    assert (select, tests, mode) == ("tests", ("tests/test_a.py",), "full")
    assert digest and digest not in rec311


def test_two_runtime_versions_on_one_tree_keep_one_record_each(tmp_path, monkeypatch):
    repo, s = setup(tmp_path)
    queue = merge(repo, s["b0"], s["h2"])
    recs = {}
    for leg, out in (("3.11", PY311), ("3.13", PY313)):
        runtime(monkeypatch, {"python": out})
        monkeypatch.setenv("RCO_TESTS_LEG", leg)
        recs[leg] = passed.record(repo, queue)
    assert recs["3.11"].tree == recs["3.13"].tree and recs["3.11"].env != recs["3.13"].env
    names = [r.name() for r in recs.values()]
    for leg, out in (("3.11", PY311), ("3.13", PY313)):
        runtime(monkeypatch, {"python": out})
        monkeypatch.setenv("RCO_TESTS_LEG", leg)
        assert pick(repo, s["b0"], queue, names)[:3] == ("none", (), "skip"), leg


def test_the_matrix_leg_alone_separates_records(tmp_path, monkeypatch):
    # two legs that differ only in a matrix key rco cannot see (a feature flag)
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313})
    monkeypatch.setenv("RCO_TESTS_LEG", '{"flags": "a"}')
    rec = passed.record(repo, s["h2"]).name()
    monkeypatch.setenv("RCO_TESTS_LEG", '{"flags": "b"}')
    assert pick(repo, s["b0"], s["h2"], [rec])[2] == "full"


def test_an_os_or_arch_change_does_not_skip(tmp_path, monkeypatch):
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313})
    monkeypatch.setattr(env.platform, "system", lambda: "Linux")
    monkeypatch.setattr(env.platform, "machine", lambda: "x86_64")
    # Windows and macOS report no libc, so the recorded run needs glibc for the musl step to move it
    monkeypatch.setattr(env.platform, "libc_ver", lambda: ("glibc", "2.39"))
    rec = passed.record(repo, s["h2"]).name()
    assert pick(repo, s["b0"], s["h2"], [rec])[2] == "skip"
    monkeypatch.setattr(env.platform, "machine", lambda: "arm64")
    assert pick(repo, s["b0"], s["h2"], [rec])[2] == "full"
    monkeypatch.setattr(env.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(env.platform, "system", lambda: "Darwin")
    assert pick(repo, s["b0"], s["h2"], [rec])[2] == "full"
    monkeypatch.setattr(env.platform, "system", lambda: "Linux")
    monkeypatch.setattr(env.platform, "libc_ver", lambda: ("", ""))  # musl
    assert pick(repo, s["b0"], s["h2"], [rec])[2] == "full"


def host(monkeypatch, files: dict[str, str], image: str | None = None) -> None:
    """Fake the host files the container check reads, and RCO_CONTAINER_IMAGE."""
    monkeypatch.setattr(env, "_read", lambda path: files.get(path))
    monkeypatch.delenv("container", raising=False)
    if image is None:
        monkeypatch.delenv(env.IMAGE_VAR, raising=False)
    else:
        monkeypatch.setenv(env.IMAGE_VAR, image)


DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64
DOCKER = {"/.dockerenv": ""}


def test_a_base_image_bump_on_the_same_tree_does_not_skip(tmp_path, monkeypatch):
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313})
    host(monkeypatch, DOCKER, "python@" + DIGEST_A)
    rec = passed.record(repo, s["h2"]).name()
    assert pick(repo, s["b0"], s["h2"], [rec])[2] == "skip"
    host(monkeypatch, DOCKER, "python@" + DIGEST_B)  # same tag, rebuilt base image
    assert pick(repo, s["b0"], s["h2"], [rec])[2] == "full"
    host(monkeypatch, {})  # the same tree on the runner itself
    assert env.container() == env.NONE
    assert pick(repo, s["b0"], s["h2"], [rec])[2] == "full"


def test_not_in_a_container_is_a_value_and_keeps_the_run_detected(tmp_path, monkeypatch):
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313})
    # a host that runs containers lists their mounts, but not on /etc/hostname
    host(monkeypatch, {"/proc/1/cgroup": "0::/init.scope\n",
                       "/proc/self/mountinfo": "40 1 0:40 / /var/lib/docker/overlay2/x/merged rw - overlay\n"
                       "41 1 0:41 / /var/lib/docker/containers/abc/mounts/shm rw - tmpfs\n"})
    assert not env.in_container() and env.container() == env.NONE
    rec = passed.record(repo, s["h2"])
    assert rec.env != env.NONE
    assert pick(repo, s["b0"], s["h2"], [rec.name()])[2] == "skip"


@pytest.mark.parametrize("files", [
    {"/.dockerenv": ""},
    {"/run/.containerenv": ""},
    {"/proc/1/cgroup": "12:memory:/docker/0123abcd\n"},
    {"/proc/1/cgroup": "0::/kubepods.slice/kubepods-pod1.slice/cri-containerd-1.scope\n"},
    {"/proc/self/mountinfo": "500 400 8:1 /var/lib/docker/containers/0123/hostname /etc/hostname rw - ext4\n"},
], ids=["dockerenv", "containerenv", "cgroup-v1-docker", "cgroup-kubepods", "mountinfo-hostname"])
def test_in_a_container_without_an_image_identity_runs_every_test(tmp_path, monkeypatch, files):
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313})
    host(monkeypatch, {})
    green = passed.record(repo, s["h2"]).name()
    host(monkeypatch, files)
    assert env.in_container() and env.container() is None
    rec = passed.record(repo, s["h2"])
    assert rec.env == env.NONE and "container" in env.detect(repo, s["h2"]).undetected
    assert pick(repo, s["b0"], s["h2"], [green, rec.name()])[2:] == ("full", None)


def test_a_tag_alone_is_not_an_image_identity(monkeypatch):
    host(monkeypatch, {}, "python:3.12")
    assert env.container() is None  # not detected even outside a container: the variable says one
    host(monkeypatch, DOCKER, "python:3.12@" + DIGEST_A)
    assert env.container() == "image=python:3.12@" + DIGEST_A
    host(monkeypatch, DOCKER, "  ")  # empty: as if unset
    assert env.container() is None


def test_podman_containerenv_names_the_image(monkeypatch):
    podman = '\n'.join(['engine="podman-5.2.0"', 'name="ci"', 'id="' + "c" * 64 + '"',
                         'image="docker.io/library/python:3.12"', 'imageid="' + "d" * 64 + '"', 'rootless=1'])
    host(monkeypatch, {"/run/.containerenv": podman})
    assert env.container() == "imageid=" + "d" * 64
    host(monkeypatch, {"/run/.containerenv": podman.replace("d" * 64, "e" * 64)})
    assert env.container() == "imageid=" + "e" * 64


def test_an_installed_set_change_on_the_same_tree_does_not_skip(tmp_path, monkeypatch):
    # unlocked Python: the probe lists every installed distribution
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313})
    rec = passed.record(repo, s["h2"]).name()
    runtime(monkeypatch, {"python": PY313.replace(b"9.2.0", b"9.3.0")})
    assert pick(repo, s["b0"], s["h2"], [rec])[2] == "full"


def test_a_lock_file_change_runs_every_test(tmp_path, monkeypatch):
    # a committed lock is part of the tree: a green tree with the old lock
    # narrows nothing, the lock change selects every test
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313})
    git(repo, "checkout", "-q", "main")
    l1 = write(repo, {"uv.lock": "pytest==9.2.0\n"}, "lock")
    rec = passed.record(repo, l1).name()
    l2 = write(repo, {"uv.lock": "pytest==9.3.0\n"}, "lock bump")
    r = affected(repo, l1, l2, passed=[rec])
    assert r.passed.mode == "incremental" and r.select == "all"


def installed(repo: Path, version: str | None) -> None:
    """The root node_modules the install wrote: one package, or none."""
    pkg = repo / "node_modules/x/package.json"
    pkg.parent.mkdir(parents=True, exist_ok=True)
    if version is None:
        pkg.unlink()
    else:
        pkg.write_text('{"name": "x", "version": "%s"}' % version)


def test_an_uncommitted_js_lock_keys_on_the_installed_set(tmp_path, monkeypatch):
    repo = tmp_path / "js"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    c = write(repo, {"src/a.js": "export const a = 1\n",
                     "src/a.test.js": "import {a} from './a'\ntest('a', () => a)\n"}, "js")
    runtime(monkeypatch, {"node": b"v22.1.0"})
    installed(repo, "1.0.0")
    assert "lock:js" in [x.name for x in env.detect(repo, c).components]
    rec = passed.record(repo, c).name()
    assert pick(repo, c, c, [rec])[2] == "skip"
    installed(repo, "1.1.0")
    assert pick(repo, c, c, [rec])[2] == "full"
    installed(repo, None)  # nothing installed is a state of its own, not an error (npm ls exits 1)
    assert passed.record(repo, c).env != "none" and pick(repo, c, c, [rec])[2] == "full"
    # with the lock committed the tree keys it, and node_modules is not read
    c2 = write(repo, {"package-lock.json": "{}\n"}, "lock")
    rec2 = passed.record(repo, c2).name()
    assert rec2.endswith("-env" + env.detect(repo, c2).digest)


def test_an_undetectable_environment_never_skips(tmp_path, monkeypatch):
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {})  # no python on PATH
    rec = passed.record(repo, s["h2"])
    assert rec.env == "none" and rec.name().endswith("-envnone")
    for records in ([rec.name()], [passed.Record(rec.tree, rec.parents, "0" * 16).name()]):
        select, tests, mode, digest = pick(repo, s["b0"], s["h2"], records)
        assert (select, tests, mode, digest) == ("tests", ("tests/test_a.py",), "full", None)
    # a record made in an undetected environment never matches a detected one
    runtime(monkeypatch, {"python": PY313})
    assert pick(repo, s["b0"], s["h2"], [rec.name()])[2] == "full"


def test_a_0_1_x_record_without_an_env_part_never_skips(tmp_path, monkeypatch):
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313})
    tree = git(repo, "rev-parse", s["h2"] + "^{tree}")
    assert pick(repo, s["b0"], s["h2"], ["rco-passed-" + tree])[2] == "full"


def test_record_json_shows_the_digest_and_each_component(tmp_path, monkeypatch, capsys):
    import json
    from rco import cli
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313})
    assert cli.main(["tests", "--record", "--full", "--format", "json", "--repo", str(repo)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["schema"] == "rco.tests.record/2"
    assert data["record"].endswith("-env" + data["env"]["digest"])
    names = [c["name"] for c in data["env"]["components"]]
    assert names[:len(env.COMMON)] == list(env.COMMON) and data["env"]["undetected"] == []


def test_rco_toml_adds_or_replaces_components(tmp_path, monkeypatch):
    repo, s = setup(tmp_path)
    runtime(monkeypatch, {"python": PY313, "gcc": b"gcc 13"})
    base = env.detect(repo, s["h2"])
    (repo / "rco.toml").write_text('[tests.env]\nadd = ["cmd:gcc --version", "env:MY_FLAG"]\n')
    added = env.detect(repo, s["h2"])
    assert [c.name for c in added.components][-2:] == ["cmd:gcc --version", "env:MY_FLAG"]
    assert added.digest != base.digest
    (repo / "rco.toml").write_text('[tests.env]\ncomponents = ["os"]\n')
    assert [c.name for c in env.detect(repo, s["h2"]).components] == ["os"]
    for bad in ('components = "os"', 'add = ["shell:ls"]', 'add = ["env:A B"]',
                'add = ["cmd:"]', 'add = ["lock:cobol"]', 'add = ["cmd:a \\"b"]'):
        (repo / "rco.toml").write_text(f"[tests.env]\n{bad}\n")
        with pytest.raises(UsageError):
            env.detect(repo, s["h2"])


def test_the_generated_workflow_runs_a_matrix_with_one_record_per_leg():
    from rco.init import tests_workflow_text
    from tests.test_init import _yaml_module
    job = _yaml_module().safe_load(tests_workflow_text("main"))["jobs"]["tests"]
    assert set(job["strategy"]["matrix"]) == {"os", "python-version"}
    assert job["strategy"]["fail-fast"] is False
    assert job["runs-on"] == "${{ matrix.os }}"
    assert job["env"]["RCO_TESTS_LEG"] == "${{ toJSON(matrix) }}"
    setup_py = next(st for st in job["steps"] if "setup-python" in st.get("uses", ""))
    assert setup_py["with"]["python-version"] == "${{ matrix.python-version }}"
    assert "env:RCO_TESTS_LEG" in env.COMMON  # the leg feeds every default digest
    assert "container" in env.COMMON
    text = tests_workflow_text("main")
    # a container job pins its image by digest in both places, commented until used
    assert "    # container: IMAGE@sha256:DIGEST\n" in text
    assert f"      # {env.IMAGE_VAR}: IMAGE@sha256:DIGEST\n" in text


def inventory_rows() -> dict[str, str]:
    text = (ROOT / "docs/guide/test-environments.md").read_text(encoding="utf-8")
    text = text.split("## Language matrix", 1)[0]  # the inventory, not the matrix table
    return {m.group(1): m.group(0) for m in re.finditer(r"^\| `(\w+)` \|.*$", text, re.M)}


def test_every_shipped_language_has_a_row_in_the_env_digest_inventory():
    """A language rco ships (a registry spec or a src/rco/lang package) with no
    row in the inventory would get pass records nobody checked for it."""
    pkgs = {p.name for p in (ROOT / "src/rco/lang").iterdir() if (p / "__init__.py").is_file()}
    shipped = {lang.name for lang in LANGUAGES} | pkgs
    missing = sorted(shipped - set(inventory_rows()))
    assert not missing, f"no env-digest row in docs/guide/test-environments.md for {missing}"


def test_docs_table_lists_what_each_language_feeds_the_digest():
    """docs/guide/test-environments.md stays true to the registry's TestEnv."""
    rows = inventory_rows()
    for lang in LANGUAGES:
        te, row = lang.test_env, rows[lang.name]
        if te is None:
            assert "nothing" in row, lang.name
            continue
        for c in (*te.runtime, *te.locks, *te.installed):
            shown = c.partition(":")[2] if c.startswith("cmd:") else c
            assert shown in row, (lang.name, shown)
        if te.locks and not te.installed and not te.installed_probe:
            assert "not detected" in row, lang.name


@pytest.mark.parametrize(("paths", "lang"), [
    (["src/lib.rs"], "rust"),  # unit tests inline under #[cfg(test)]
    (["Cargo.toml"], "rust"),
    (["polls/models.py", "polls/tests.py"], "python"),  # Django's tests.py
    (["checks/check_api.py"], "python"),
    (["pyproject.toml"], "python"),
    (["lib/index.js", "test/index.js"], "js"),  # mocha's test/*.js
    (["package.json"], "js"),
])
def test_a_language_is_in_scope_by_its_sources_and_manifests(paths, lang):
    assert lang in env.tree_languages(paths)
    probes = env.default_components(paths)
    assert pick_lang(lang).test_env.runtime[0] in probes


@pytest.mark.parametrize("path", ["tests/fixtures/sample.rs", "testdata/a.go", "vendor/x/y.js",
                                  "node_modules/a/index.js", "src/__snapshots__/a.py"])
def test_fixture_and_vendored_files_are_not_the_project_language(path):
    assert env.tree_languages([path]) == []


def test_go_downloading_lines_do_not_change_a_probe(tmp_path):
    code = ("import sys; sys.stdout.write('go1.22\\n'); "
            "sys.stderr.write('go: downloading example.com/m v1.0.0\\n' if len(sys.argv) > 1 else '')")
    first = env._run([sys.executable, "-c", code, "x"], tmp_path)
    again = env._run([sys.executable, "-c", code], tmp_path)
    assert first is not None and first == again


def test_probe_component_is_checked():
    assert env.check_component("probe:python") == ""
    assert "probe: takes one of" in env.check_component("probe:cobol")


@pytest.mark.parametrize("lock", ["test/fixtures/app/package-lock.json",  # a fixture's lock
                                  "packages/one/package-lock.json"])  # one sub-package's lock
def test_a_lock_below_the_root_does_not_key_the_project(tmp_path, monkeypatch, lock):
    repo = tmp_path / "js"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    c = write(repo, {"package.json": "{}\n", "src/a.js": "export const a = 1\n", lock: "{}\n"}, "js")
    runtime(monkeypatch, {"node": b"v22.1.0"})
    installed(repo, "1.0.0")
    rec = passed.record(repo, c).name()
    assert pick(repo, c, c, [rec])[2] == "skip"
    installed(repo, "1.1.0")
    assert pick(repo, c, c, [rec])[2] == "full"  # the root's installed set drifted


def test_the_checkout_path_does_not_change_a_probe(tmp_path):
    code = "import os; print('problems in', os.getcwd())"
    one, two = tmp_path / "a" / "repo", tmp_path / "b" / "repo"
    one.mkdir(parents=True)
    two.mkdir(parents=True)
    a, b = env._run([sys.executable, "-c", code], one), env._run([sys.executable, "-c", code], two)
    assert a is not None and a == b and b"<top>" in a


def test_an_empty_variable_counts_as_unset(tmp_path, monkeypatch):
    monkeypatch.delenv("RCO_EMPTY_FLAG", raising=False)
    unset = env.probe("env:RCO_EMPTY_FLAG", tmp_path, [])
    monkeypatch.setenv("RCO_EMPTY_FLAG", "")
    assert env.probe("env:RCO_EMPTY_FLAG", tmp_path, []) == unset
    monkeypatch.setenv("RCO_EMPTY_FLAG", "-C debuginfo=0")
    assert env.probe("env:RCO_EMPTY_FLAG", tmp_path, []) != unset


def test_an_env_pattern_keys_every_matching_variable(tmp_path, monkeypatch):
    """env:NAME with `*` (card 1433): CARGO_PROFILE_*, CARGO_TARGET_*_RUSTFLAGS,
    ORG_GRADLE_PROJECT_* are families, not one name."""
    for k in [k for k in __import__("os").environ if k.startswith("RCO_PAT_")]:
        monkeypatch.delenv(k)
    top = tmp_path
    none = env.probe("env:RCO_PAT_*_FLAGS", top, [])
    monkeypatch.setenv("RCO_PAT_A_FLAGS", "")  # empty counts as unset
    assert env.probe("env:RCO_PAT_*_FLAGS", top, []) == none
    monkeypatch.setenv("RCO_PAT_A_FLAGS", "-x")
    one = env.probe("env:RCO_PAT_*_FLAGS", top, [])
    assert one != none
    monkeypatch.setenv("RCO_PAT_A_OTHER", "-x")  # not matched
    assert env.probe("env:RCO_PAT_*_FLAGS", top, []) == one
    monkeypatch.setenv("RCO_PAT_A_FLAGS", "-y")
    assert env.probe("env:RCO_PAT_*_FLAGS", top, []) not in (one, none)
    monkeypatch.setenv("RCO_PAT_B_FLAGS", "-y")
    assert env.probe("env:RCO_PAT_*_FLAGS", top, []) not in (one, none)
    # a pattern is not the plain variable of the same text
    assert env.probe("env:RCO_PAT_*_FLAGS", top, []) != env.probe("env:RCO_PAT_A_FLAGS", top, [])
    assert env.check_component("env:CARGO_PROFILE_*") == ""
    assert env.check_component("env:A-*") != ""


def test_os_version_reads_the_distribution_not_the_kernel(monkeypatch):
    """Card 1420: a kernel bump (platform.release) must not change the digest;
    a distro release bump must. OS name is the separate `os` component."""
    files = {"/etc/os-release": 'NAME="Ubuntu"\nID=ubuntu\nVERSION_ID="24.04"\n'}
    monkeypatch.setattr(env, "_read", files.get)
    monkeypatch.setattr(env.platform, "release", lambda: "6.8.0-1017-azure")
    monkeypatch.setattr(env.platform, "mac_ver", lambda: ("", ("", "", ""), ""))
    monkeypatch.setattr(env.platform, "win32_ver", lambda: ("", "", "", ""))
    first = env.probe("os_version", Path("."), [])
    text = env.os_version()
    assert "ubuntu 24.04" in text
    assert "6.8.0-1017-azure" not in text
    monkeypatch.setattr(env.platform, "release", lambda: "6.11.0-1018-azure")  # another runner kernel
    assert env.probe("os_version", Path("."), []) == first
    assert "6.11.0-1018-azure" not in env.os_version()
    files["/etc/os-release"] = 'ID=ubuntu\nVERSION_ID="22.04"\n'  # same kernel, older image
    assert env.probe("os_version", Path("."), []) != first
    monkeypatch.setattr(env.platform, "mac_ver", lambda: ("15.1", ("", "", ""), "arm64"))
    assert "15.1" in env.os_version()


def test_every_variable_the_guide_lists_is_in_the_defaults():
    """The other direction of the inventory check: an `env:NAME` in a language's
    row of the guide is in its TestEnv, so dropping one from the registry fails."""
    rows = inventory_rows()
    for lang in LANGUAGES:
        if lang.test_env is None:
            continue
        listed = set(re.findall(r"`(env:[A-Za-z0-9_*]+)`", rows[lang.name].split("|")[2]))
        assert listed <= set(lang.test_env.runtime), (lang.name, listed - set(lang.test_env.runtime))
