"""Tests for the optional shadow-only advisory plugin."""
from __future__ import annotations

import json
from pathlib import Path

from rco.conform import advisory
from rco.conform.manifest import ProtocolDecl
from rco.conform.results import Finding, Status
from rco.conform.run import conform
from rco.conform.spec import ProtocolSpec, SpecTransition
from rco.core.output import Exit


def test_three_way_decision_profile() -> None:
    assert advisory.decide_three_way(0.92) == "accept"
    assert advisory.decide_three_way(0.50) == "grey"
    assert advisory.decide_three_way(0.10) == "reject"


def test_flags_invariant_contradiction_and_suggests_mapping(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".rco").mkdir()
    src = tmp_path / "src" / "lease.py"
    src.parent.mkdir()
    src.write_text(
        "def finish():\n"
        "    # allow duplicate done transitions when retrying\n"
        "    return True\n",
        encoding="utf-8",
    )
    decl = ProtocolDecl(
        name="lease",
        mode="enforced",
        backend="spec_table",
        model="models/lease.json",
        code=("src/lease.py",),
        invariants=("no_dup_done",),
        spec=ProtocolSpec(
            name="lease",
            states=("live", "done"),
            transitions=(SpecTransition("L3", "live", "done", "lease_done", ("src/lease.py:finish",)),),
        ),
    )
    bypass = [Finding("lease", "bypass", "src/lease.py:lease_done_helper", "anchored write", "unmapped write")]
    items = advisory.run_shadow(tmp_path, decl, bypass, mode="shadow")
    assert any(i.kind == "invariant_contradiction" and i.verdict in ("accept", "grey") for i in items)
    assert any(i.kind == "mapping_suggestion" and "L3" in i.suggestion for i in items)

    log_file = tmp_path / ".rco" / "shadow" / "rco_conform_advisory.jsonl"
    assert log_file.is_file()
    rows = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == len(items)
    assert all(r["schema"] == advisory.ADVISORY_SCHEMA for r in rows)

    # Opt-out writes nothing and returns empty
    monkeypatch.setenv(advisory.ENV_MODE, "off")
    assert advisory.run_shadow(tmp_path, decl, bypass) == []


def test_shadow_advisory_is_strictly_non_blocking_and_fail_open(tmp_path: Path) -> None:
    (tmp_path / "models").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "lease.py").write_text(
        "def finish():\n"
        "    # allow duplicate done transitions\n"
        "    return 'done'\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_lease.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    (tmp_path / "models" / "lease.json").write_text(json.dumps({
        "version": 1,
        "name": "lease",
        "states": ["live", "done"],
        "initial_states": ["live"],
        "terminal_states": ["done"],
        "transitions": [{"id": "L3", "from": "live", "to": "done", "operation": "finish"}],
    }), encoding="utf-8")
    (tmp_path / "conformance.toml").write_text(
        'version = 1\n\n'
        '[protocol.lease]\n'
        'mode = "enforced"\n'
        'backend = "spec_table"\n'
        'model = "models/lease.json"\n'
        'code = ["src/lease.py"]\n'
        'invariants = ["no_dup_done"]\n'
        'concurrency_tests = ["tests/test_lease.py"]\n'
        '[[protocol.lease.transitions]]\n'
        'id = "L3"\n'
        'from = "live"\n'
        'to = "done"\n'
        'operation = "finish"\n'
        'anchors = ["src/lease.py:finish"]\n',
        encoding="utf-8",
    )
    outcome = conform(tmp_path, "conformance.toml", base=None, only=None, classifier_mode="shadow")
    # Advisory contradiction is logged, never blocks conform exit code
    assert outcome.exit == Exit.OK
    assert outcome.summary.findings == []
    assert "advisory lease: invariant_contradiction" in outcome.log

    # Fail-open on scorer exception
    def boom(_inv: str, _comment: str) -> float:
        raise RuntimeError("model unavailable")

    decl = ProtocolDecl(name="lease", mode="enforced", backend="spec_table", model="m.json",
                        code=("src/lease.py",), invariants=("no_dup_done",))
    assert advisory.run_shadow(tmp_path, decl, mode="shadow", scorer=boom) == []
