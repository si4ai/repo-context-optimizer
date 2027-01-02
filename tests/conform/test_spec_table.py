"""Tests for SpecTableAdapter (YAML/JSON state-table backend)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from rco.conform.adapters import ModelBackendAdapter
from rco.conform.replay import replay_events
from rco.conform.results import Status
from rco.conform.run import conform
from rco.conform.spec import Check, ProtocolSpec
from rco.conform.spec_table import (
    SpecTableAdapter,
    SpecTableError,
    _parse_yaml_subset,
    parse_data,
    parse_table,
)
from rco.core.output import Exit


SAMPLE_YAML = """# state table for a lease lifecycle
version: 1
name: lease
states: [none, ring, live, done, expired]
initial_states: [none]
terminal_states: [done, expired]
invariants:
  - no_dup_done
transitions:
  - id: L1
    from: none
    to: ring
    operation: lease_ring
    anchors: [src/lease.py:ring]
  - id: L2
    from: ring
    to: live
    operation: lease_take
  - id: L3
    from: live
    to: done
    operation: lease_done
  - id: L4
    from: live
    to: expired
    operation: lease_expire
forbidden:
  - from: done
    to: live
    operation: lease_take
checks:
  - id: valid_states
    expect: pass
  - id: reachable
    expect: pass
  - id: no_deadlock
    expect: pass
  - id: deterministic
    expect: pass
  - id: no_forbidden
    expect: pass
"""


def test_adapter_protocol_and_capabilities() -> None:
    adapter = SpecTableAdapter()
    assert isinstance(adapter, ModelBackendAdapter)
    cap = adapter.capabilities()
    assert cap.backend == "spec_table"
    assert cap.exhaustive is True
    assert cap.exports_traces is True


def test_stdlib_yaml_subset_parser_works_without_pyyaml() -> None:
    data = _parse_yaml_subset(SAMPLE_YAML)
    parsed = parse_table(data)
    assert parsed.spec.name == "lease"
    assert parsed.spec.states == ("none", "ring", "live", "done", "expired")
    assert len(parsed.spec.transitions) == 4
    assert parsed.spec.transitions[0].anchors == ("src/lease.py:ring",)
    assert parsed.forbidden == (("done", "lease_take", "live"),)


def test_json_and_yaml_run_checks_pass(tmp_path: Path) -> None:
    yml = tmp_path / "lease.yaml"
    yml.write_text(SAMPLE_YAML, encoding="utf-8")
    js = tmp_path / "lease.json"
    js.write_text(json.dumps(_parse_yaml_subset(SAMPLE_YAML)), encoding="utf-8")

    adapter = SpecTableAdapter()
    for model in (yml, js):
        spec = adapter.extract_spec(model)
        results = adapter.run_checks(spec, model)
        assert len(results) == 5
        assert all(r.ok for r in results)


def test_detects_unreachable_deadlock_nondeterminism_and_forbidden(tmp_path: Path) -> None:
    bad = {
        "version": 1,
        "name": "broken",
        "states": ["a", "b", "c", "orphan"],
        "initial_states": ["a"],
        "terminal_states": ["c"],
        "transitions": [
            {"id": "T1", "from": "a", "to": "b", "operation": "go"},
            {"id": "T2", "from": "a", "to": "c", "operation": "go"},
            {"id": "T3", "from": "c", "to": "a", "operation": "reset"},
        ],
        "forbidden": [{"from": "c", "to": "a", "operation": "reset"}],
        "checks": [
            {"id": "reachable", "expect": "pass"},
            {"id": "no_deadlock", "expect": "pass"},
            {"id": "deterministic", "expect": "pass"},
            {"id": "no_forbidden", "expect": "pass"},
        ],
    }
    model = tmp_path / "broken.json"
    model.write_text(json.dumps(bad), encoding="utf-8")
    adapter = SpecTableAdapter()
    spec = adapter.extract_spec(model)
    by_id = {r.check: r for r in adapter.run_checks(spec, model)}
    assert by_id["reachable"].status is Status.COUNTEREXAMPLE
    assert "orphan" in by_id["reachable"].detail
    assert by_id["no_deadlock"].status is Status.COUNTEREXAMPLE
    assert "b" in by_id["no_deadlock"].detail
    assert by_id["deterministic"].status is Status.COUNTEREXAMPLE
    assert by_id["no_forbidden"].status is Status.COUNTEREXAMPLE


def test_mutant_expect_violation_passes_when_counterexample_found(tmp_path: Path) -> None:
    model = tmp_path / "mutant.json"
    model.write_text(json.dumps({
        "version": 1,
        "name": "m",
        "states": ["a", "b"],
        "initial_states": ["a"],
        "terminal_states": [],
        "transitions": [{"id": "T1", "from": "a", "to": "b", "operation": "step"}],
        "checks": [{"id": "no_deadlock", "expect": "violation"}],
    }), encoding="utf-8")
    adapter = SpecTableAdapter()
    spec = adapter.extract_spec(model)
    res = adapter.run_checks(spec, model)
    assert len(res) == 1 and res[0].ok


def test_missing_or_malformed_model_fails_closed(tmp_path: Path) -> None:
    adapter = SpecTableAdapter()
    missing = adapter.run_checks(ProtocolSpec("x"), tmp_path / "nope.json")
    assert missing[0].status is Status.TOOL_ERROR and not missing[0].ok

    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not json", encoding="utf-8")
    bad = adapter.run_checks(ProtocolSpec("x"), bad_file)
    assert bad[0].status is Status.TOOL_ERROR and not bad[0].ok

    with pytest.raises(SpecTableError):
        parse_table(parse_data('{"version": 99, "states": ["a"]}', ".json"))


def test_export_traces_replays_at_full_edge_coverage(tmp_path: Path) -> None:
    model = tmp_path / "lease.yaml"
    model.write_text(SAMPLE_YAML, encoding="utf-8")
    adapter = SpecTableAdapter()
    spec = adapter.extract_spec(model)
    events = list(adapter.export_traces(spec, model) or ())
    assert events
    rep = replay_events(spec, events, initial_states=("none",))
    assert rep.ok
    assert rep.coverage_pct == 100.0


def test_end_to_end_conform_with_spec_table_zero_verifiers(tmp_path: Path) -> None:
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "lease.yaml").write_text(SAMPLE_YAML, encoding="utf-8")
    (tmp_path / "conformance.toml").write_text(
        'version = 1\n\n'
        '[protocol.lease]\n'
        'mode = "enforced"\n'
        'backend = "spec_table"\n'
        'model = "models/lease.yaml"\n',
        encoding="utf-8",
    )
    outcome = conform(tmp_path, "conformance.toml", base=None, only=None, classifier_mode="off")
    assert outcome.exit == Exit.OK
    assert outcome.summary.passed == 5
