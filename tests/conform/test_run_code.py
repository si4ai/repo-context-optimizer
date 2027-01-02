"""rco conform CLI: static code checks, bypass scan, fingerprints and the tlc backend."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from rco import cli
from rco.conform import mapping
from rco.conform import manifest as mf
from rco.conform.tla import find_jar, find_java
from rco.core.output import Exit

CODE = '''from enum import Enum


class JobState(Enum):
    queued = "queued"
    running = "running"


def claim(cn, state):
    if state == "queued":
        cn.execute("UPDATE jobs SET state = 'running'")
'''

MANIFEST = '''
version = 1

[protocol.jobs]
mode = "enforced"
backend = "tlc"
model = "spec/Counter.tla"
code = ["src/jobs.py"]
state_stores = ["jobs"]
states = ["queued", "running"]
concurrency_tests = ["tests/test_jobs_race.py"]
fingerprint = "{fp}"

[[protocol.jobs.transitions]]
id = "claim"
from = "queued"
to = "running"
operation = "claim"
anchors = ["src/jobs.py:claim"]
'''

TLA = """---- MODULE Counter ----
""" + "EXTENDS " + chr(78) + """aturals
VARIABLE x
Init == x = 0
Next == x' = IF x < 2 THEN x + 1 ELSE x
Spec == Init /\\ [][Next]_x
Below == x < 3
====
"""


def _git(repo: Path, *args: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", *args], cwd=repo, check=True, env=env, capture_output=True)


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    for d in ("src", "spec", "tests"):
        (repo / d).mkdir(parents=True)
    _git(repo, "init", "-q")
    (repo / "src" / "jobs.py").write_text(CODE, encoding="utf-8")
    (repo / "spec" / "Counter.tla").write_text(TLA, encoding="utf-8")
    (repo / "spec" / "Counter.cfg").write_text("INIT Init\nNEXT Next\nINVARIANT Below\n", encoding="utf-8")
    (repo / "tests" / "test_jobs_race.py").write_text("def test_race():\n    pass\n", encoding="utf-8")
    decl = mf.loads(MANIFEST.format(fp="")).protocol("jobs")
    assert decl is not None
    (repo / "conformance.toml").write_text(MANIFEST.format(fp=mapping.code_fingerprint(repo, decl)), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _run(repo: Path, capsys, *extra: str) -> tuple[int, str]:
    code = cli.main(["conform", "--repo", str(repo), *extra])
    return code, capsys.readouterr().out


@pytest.fixture(autouse=True)
def _no_telemetry(monkeypatch):
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")


def test_formatting_only_edit_passes_and_logic_edit_is_drift(tmp_path, capsys, monkeypatch):
    if not (find_java() and find_jar()):
        pytest.skip("java and tla2tools.jar are needed")
    repo = _repo(tmp_path)
    code, out = _run(repo, capsys)
    assert code == Exit.OK and out == ""
    p = repo / "src" / "jobs.py"
    p.write_text(CODE.replace("if state == \"queued\":", "if (state == 'queued'):") + "\n# comment\n", encoding="utf-8")
    code, out = _run(repo, capsys)
    assert code == Exit.OK and out == ""
    p.write_text(CODE.replace("'running'", "'done'"), encoding="utf-8")
    code, out = _run(repo, capsys)
    assert code == Exit.FINDINGS and "fingerprint" in out


def test_unmapped_write_fails_unless_allowlisted(tmp_path, capsys):
    repo = _repo(tmp_path)
    (repo / "src" / "sneak.py").write_text("def sneak(cn):\n    cn.execute(\"DELETE FROM jobs\")\n", encoding="utf-8")
    code, out = _run(repo, capsys, "--protocol", "jobs")
    assert code == Exit.FINDINGS and "bypass src/sneak.py:2 sneak" in out
    manifest = repo / "conformance.toml"
    manifest.write_text(manifest.read_text(encoding="utf-8") + '\n[[protocol.jobs.bypass_allowlist]]\n'
                        'path = "src/sneak.py::sneak"\nreason = "cleanup"\n', encoding="utf-8")
    code, out = _run(repo, capsys, "--base", "HEAD")
    assert code == Exit.FINDINGS and "weakening allowlist" in out


def test_missing_pairing_fails_enforced(tmp_path, capsys):
    repo = _repo(tmp_path)
    manifest = repo / "conformance.toml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace(
        'concurrency_tests = ["tests/test_jobs_race.py"]\n', ""), encoding="utf-8")
    code, out = _run(repo, capsys)
    assert code == Exit.FINDINGS and "pairing" in out


def test_shadow_code_findings_stay_in_the_log(tmp_path, capsys):
    repo = _repo(tmp_path)
    (repo / "src" / "sneak.py").write_text("def sneak(cn):\n    cn.execute(\"DELETE FROM jobs\")\n", encoding="utf-8")
    manifest = repo / "conformance.toml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace('mode = "enforced"', 'mode = "shadow"'),
                        encoding="utf-8")
    log = tmp_path / "log.txt"
    code = cli.main(["conform", "--repo", str(repo), "--log", str(log)])
    assert code == Exit.OK and capsys.readouterr().out == ""
    assert "shadow" in log.read_text(encoding="utf-8") and "bypass" in log.read_text(encoding="utf-8")
