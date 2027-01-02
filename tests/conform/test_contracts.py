"""Tests for cross-repo versioned protocol contracts."""
from __future__ import annotations

import json
from pathlib import Path

from rco.conform import manifest as mf, weaken
from rco.conform.contracts import (
    compare_peer_specs,
    load_contract,
    loads_contract,
    verify_contract,
)
from rco.conform.run import conform
from rco.conform.spec import ProtocolSpec, SpecTransition
from rco.core.output import Exit


CONTRACT_YAML = """schema: rco.conform.contract/1
contract: wake-relay
version: "1"
states: [queued, sent, done, expired]
provider_ops: [wake_sent, wake_expire]
consumer_ops: [wake_done]
transitions:
  - id: C1
    from: queued
    to: sent
    operation: wake_sent
  - id: C2
    from: sent
    to: done
    operation: wake_done
  - id: C3
    from: sent
    to: expired
    operation: wake_expire
"""


def _provider_spec() -> ProtocolSpec:
    return ProtocolSpec(
        name="wake_server",
        states=("none", "queued", "sent", "done", "expired"),
        transitions=(
            SpecTransition("P0", "none", "queued", "wake_queue"),
            SpecTransition("P1", "queued", "sent", "wake_sent"),
            SpecTransition("P2", "sent", "done", "wake_done"),
            SpecTransition("P3", "sent", "expired", "wake_expire"),
        ),
    )


def _consumer_spec() -> ProtocolSpec:
    return ProtocolSpec(
        name="wake_relay",
        states=("queued", "sent", "done", "expired"),
        transitions=(
            SpecTransition("R1", "sent", "done", "wake_done"),
        ),
    )


def test_matching_cross_repo_contract_passes() -> None:
    contract = loads_contract(CONTRACT_YAML, ".yaml")
    findings = compare_peer_specs(_provider_spec(), _consumer_spec(), contract, expected_version="1")
    assert findings == []


def test_cross_repo_contract_mismatch_caught() -> None:
    contract = loads_contract(CONTRACT_YAML, ".yaml")

    # 1. Version skew
    ver_fail = verify_contract(_provider_spec(), contract, role="provider", expected_version="2")
    assert any("version" in f.item for f in ver_fail)

    # 2. Consumer uses an edge the provider dropped
    broken_provider = ProtocolSpec(
        name="wake_server",
        states=("queued", "sent", "done", "expired"),
        transitions=(
            SpecTransition("P1", "queued", "sent", "wake_sent"),
            SpecTransition("P3", "sent", "expired", "wake_expire"),
        ),
    )
    peer_fail = compare_peer_specs(broken_provider, _consumer_spec(), contract, expected_version="1")
    assert any("peer_edge" in f.item and "wake_done" in f.expected for f in peer_fail)

    # 3. Missing state and missing consumer op
    broken_consumer = ProtocolSpec(
        name="wake_relay",
        states=("queued", "sent"),
        transitions=(),
    )
    cons_fail = verify_contract(broken_consumer, contract, role="consumer", expected_version="1")
    items = {f.item for f in cons_fail}
    assert "wake-relay:state:done" in items
    assert "wake-relay:op:wake_done" in items


def test_manifest_contract_integration_and_weakening(tmp_path: Path) -> None:
    (tmp_path / "models").mkdir()
    (tmp_path / "contracts").mkdir()
    (tmp_path / "models" / "wake.json").write_text(json.dumps({
        "version": 1,
        "name": "wake",
        "states": ["queued", "sent", "done", "expired"],
        "initial_states": ["queued"],
        "terminal_states": ["done", "expired"],
        "transitions": [
            {"id": "P1", "from": "queued", "to": "sent", "operation": "wake_sent"},
            {"id": "P2", "from": "sent", "to": "done", "operation": "wake_done"},
            {"id": "P3", "from": "sent", "to": "expired", "operation": "wake_expire"},
        ],
    }), encoding="utf-8")
    cpath = tmp_path / "contracts" / "wake-relay.yaml"
    cpath.write_text(CONTRACT_YAML, encoding="utf-8")
    assert load_contract(cpath).version == "1"

    base_toml = (
        'version = 1\n\n'
        '[protocol.wake]\n'
        'mode = "enforced"\n'
        'backend = "spec_table"\n'
        'model = "models/wake.json"\n\n'
        '[contract.wake_relay]\n'
        'version = "1"\n'
        'role = "provider"\n'
        'protocol = "wake"\n'
        'peer = "grokbot-wake-relay"\n'
        'spec = "contracts/wake-relay.yaml"\n'
    )
    (tmp_path / "conformance.toml").write_text(base_toml, encoding="utf-8")
    ok = conform(tmp_path, "conformance.toml", base=None, only=None, classifier_mode="off")
    assert ok.exit == Exit.OK

    # Version mismatch fails enforced run
    (tmp_path / "conformance.toml").write_text(base_toml.replace('version = "1"', 'version = "2"'), encoding="utf-8")
    bad = conform(tmp_path, "conformance.toml", base=None, only=None, classifier_mode="off")
    assert bad.exit == Exit.FINDINGS
    assert any(f.where == "contract" for f in bad.summary.findings)

    # Removing contract is flagged as a manifest weakening
    base_m = mf.loads(base_toml)
    head_m = mf.loads(base_toml.split("[contract.wake_relay]")[0])
    w = weaken.compare(base_m, head_m)
    assert any(item.kind == "contract_removed" for item in w)
