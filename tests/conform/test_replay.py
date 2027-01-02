"""Tests for runtime JSONL trace replay and model-edge coverage."""
from __future__ import annotations

import json
from pathlib import Path

from rco.conform.replay import (
    load_baseline_coverage,
    replay_events,
    replay_files,
    replay_text,
    run_cli,
)
from rco.conform.run import conform
from rco.conform.spec import ProtocolSpec, SpecTransition
from rco.core.output import Exit


def _wake_spec() -> ProtocolSpec:
    return ProtocolSpec(
        name="wake",
        states=("none", "queued", "sent", "missed", "taken"),
        transitions=(
            SpecTransition("Q1", "none", "queued", "wake_queue"),
            SpecTransition("Q2", "queued", "sent", "wake_sent"),
            SpecTransition("Q3", "queued", "missed", "wake_owed"),
            SpecTransition("Q4", "sent", "taken", "wake_take"),
        ),
    )


def _ev(entity: str, op: str, before: str, after: str, proto: str = "wake", reason: str = "ok") -> dict:
    return {
        "schema": "rco.conform.trace/1",
        "protocol": proto,
        "entity": entity,
        "op": op,
        "before": before,
        "after": after,
        "reason": reason,
    }


def test_valid_trace_and_edge_coverage() -> None:
    spec = _wake_spec()
    events = [
        _ev("w1", "wake_queue", "none", "queued"),
        _ev("w1", "wake_sent", "queued", "sent"),
        _ev("w1", "wake_take", "sent", "taken"),
    ]
    res = replay_events(spec, events, initial_states=("none",), final_states={"w1": "taken"})
    assert res.ok
    assert res.events == 3
    assert res.entities == 1
    assert res.coverage_pct == 75.0
    assert ("queued", "wake_owed", "missed") in res.uncovered_edges
    assert "75.00%" in res.markdown()


def test_fails_on_unknown_op_forbidden_edge_and_missing_event() -> None:
    spec = _wake_spec()
    events = [
        _ev("w1", "wake_queue", "none", "queued"),
        _ev("w1", "bogus_op", "queued", "sent"),
        _ev("w2", "wake_take", "queued", "taken"),  # forbidden edge
        _ev("w3", "wake_queue", "none", "queued"),
        _ev("w3", "wake_take", "sent", "taken"),    # missing queued->sent event
    ]
    res = replay_events(spec, events, final_states={"w3": "missed"})
    assert not res.ok
    actuals = " | ".join(f.actual for f in res.findings)
    assert "unknown op bogus_op" in actuals
    assert "queued -[wake_take]-> taken" in actuals
    assert "missing event" in actuals


def test_fails_on_empty_trace_and_pii_payload_fields() -> None:
    spec = _wake_spec()
    empty = replay_text(spec, "   \n\n")
    assert not empty.ok
    assert "empty" in empty.findings[0].actual

    bad = json.dumps({
        "schema": "rco.conform.trace/1",
        "protocol": "wake",
        "entity": "w1",
        "op": "wake_queue",
        "before": "none",
        "after": "queued",
        "payload": "raw-secret-text",
    })
    rejected = replay_text(spec, bad + "\n")
    assert not rejected.ok
    assert "outside the metadata schema" in rejected.findings[0].actual


def test_gate_newly_uncovered_edges_and_min_coverage(tmp_path: Path) -> None:
    spec = _wake_spec()
    full_events = [
        _ev("w1", "wake_queue", "none", "queued"),
        _ev("w1", "wake_sent", "queued", "sent"),
        _ev("w1", "wake_take", "sent", "taken"),
        _ev("w2", "wake_queue", "none", "queued"),
        _ev("w2", "wake_owed", "queued", "missed"),
    ]
    baseline_res = replay_events(spec, full_events)
    assert baseline_res.coverage_pct == 100.0
    base_file = tmp_path / "baseline.json"
    base_file.write_text(json.dumps(baseline_res.to_dict()), encoding="utf-8")
    loaded = load_baseline_coverage(base_file)
    assert len(loaded) == 4

    partial = replay_events(
        spec, full_events[:2],
        baseline_covered=loaded,
        gate_new_uncovered=True,
        min_coverage=80.0,
    )
    assert not partial.ok
    assert len(partial.newly_uncovered_edges) == 2
    assert any(f.where == "coverage" and "newly uncovered" in f.actual for f in partial.findings)
    assert any(f.item == "edge_coverage" for f in partial.findings)


def test_cli_replay_and_manifest_integrated_traces(tmp_path: Path) -> None:
    (tmp_path / "models").mkdir()
    (tmp_path / "traces").mkdir()
    (tmp_path / "models" / "wake.json").write_text(json.dumps({
        "version": 1,
        "name": "wake",
        "states": ["none", "queued", "sent", "taken"],
        "initial_states": ["none"],
        "terminal_states": ["taken"],
        "transitions": [
            {"id": "Q1", "from": "none", "to": "queued", "operation": "wake_queue"},
            {"id": "Q2", "from": "queued", "to": "sent", "operation": "wake_sent"},
            {"id": "Q4", "from": "sent", "to": "taken", "operation": "wake_take"},
        ],
    }), encoding="utf-8")
    trace_file = tmp_path / "traces" / "wake.jsonl"
    trace_file.write_text(
        "\n".join(json.dumps(e) for e in [
            _ev("w1", "wake_queue", "none", "queued"),
            _ev("w1", "wake_sent", "queued", "sent"),
            _ev("w1", "wake_take", "sent", "taken"),
        ]) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "conformance.toml").write_text(
        'version = 1\n\n'
        '[protocol.wake]\n'
        'mode = "enforced"\n'
        'backend = "spec_table"\n'
        'model = "models/wake.json"\n'
        'traces = ["traces/wake.jsonl"]\n'
        'min_edge_coverage = 100.0\n'
        'initial_states = ["none"]\n',
        encoding="utf-8",
    )

    out_json = tmp_path / "cov.json"
    code = run_cli(tmp_path, "conformance.toml", "wake", [], "json", out_json)
    assert code == Exit.OK
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["coverage_pct"] == 100.0

    outcome = conform(tmp_path, "conformance.toml", base=None, only=None, classifier_mode="off")
    assert outcome.exit == Exit.OK
    assert "edge coverage 100.00%" in outcome.log

    # Missing file fails closed
    missing = replay_files(_wake_spec(), [tmp_path / "missing.jsonl"])
    assert not missing.ok
