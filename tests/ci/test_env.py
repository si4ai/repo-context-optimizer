"""The environment digest a pass record carries (rco.ci.env, card 1422).

The same git tree can pass on one runtime and fail on another, so a record
of a green tree only skips or narrows a run in the same environment. The
probes are faked here (`_run`, platform), so each case says exactly which
part of the environment moved.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from rco.ci import env, passed
from rco.ci.affected import affected
from rco.core.output import UsageError
from rco.registry import LANGUAGES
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


def test_an_uncommitted_js_lock_keys_on_the_installed_set(tmp_path, monkeypatch):
    repo = tmp_path / "js"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    c = write(repo, {"src/a.js": "export const a = 1\n",
                     "src/a.test.js": "import {a} from './a'\ntest('a', () => a)\n"}, "js")
    runtime(monkeypatch, {"node": b"v22.1.0", "npm": b'{"dependencies": {"x": "1.0.0"}}'})
    assert "lock:js" in [x.name for x in env.detect(repo, c).components]
    rec = passed.record(repo, c).name()
    assert pick(repo, c, c, [rec])[2] == "skip"
    runtime(monkeypatch, {"node": b"v22.1.0", "npm": b'{"dependencies": {"x": "1.1.0"}}'})
    assert pick(repo, c, c, [rec])[2] == "full"
    runtime(monkeypatch, {"node": b"v22.1.0"})  # npm ls fails: not detected
    assert passed.record(repo, c).env == "none"
    # with the lock committed the tree keys it, and npm is not asked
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
    assert cli.main(["tests", "--record", "--format", "json", "--repo", str(repo)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["schema"] == "rco.tests.record/2"
    assert data["record"].endswith("-env" + data["env"]["digest"])
    names = [c["name"] for c in data["env"]["components"]]
    assert names[:4] == list(env.COMMON) and data["env"]["undetected"] == []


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
            if lang.name == "python":
                shown = "python -c"
            assert shown in row, (lang.name, shown)
        if te.locks and not te.installed:
            assert "not detected" in row, lang.name
