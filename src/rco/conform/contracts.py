"""Cross-repo versioned protocol contracts.

Two repositories share a versioned contract spec (JSON or YAML) describing the
states, transitions and optional role-scoped operations both sides agree on.
Each side verifies its local ProtocolSpec against the shared contract, and a
two-sided helper verifies provider and consumer specs together.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rco.conform.results import Finding, Status
from rco.conform.spec import ProtocolSpec, SpecTransition
from rco.conform.spec_table import SpecTableError, load_data, parse_data

CONTRACT_SCHEMA = "rco.conform.contract/1"
ROLES = ("provider", "consumer", "peer")
CONTRACT_KEYS = {
    "schema", "contract", "version", "states", "transitions",
    "provider_ops", "consumer_ops",
}


class ContractError(ValueError):
    """A contract spec file is malformed."""


@dataclass(frozen=True)
class ContractSpec:
    """Shared versioned protocol contract between two repositories."""

    name: str
    version: str
    states: tuple[str, ...]
    transitions: tuple[SpecTransition, ...]
    provider_ops: tuple[str, ...] = ()
    consumer_ops: tuple[str, ...] = ()

    def edges(self) -> frozenset[tuple[str, str, str]]:
        return frozenset((t.source, t.operation, t.target) for t in self.transitions)


def _str_list(data: dict[str, Any], key: str) -> tuple[str, ...]:
    raw = data.get(key)
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(v, str) and v for v in raw):
        raise ContractError(f"{key}: expected a list of non-empty strings")
    return tuple(raw)


def parse_contract(data: dict[str, Any]) -> ContractSpec:
    extra = sorted(set(data) - CONTRACT_KEYS)
    if extra:
        raise ContractError(f"unknown key(s): {', '.join(extra)}")
    schema = data.get("schema", CONTRACT_SCHEMA)
    if schema != CONTRACT_SCHEMA:
        raise ContractError(f"unsupported schema {schema!r}; expected {CONTRACT_SCHEMA}")
    name = data.get("contract")
    if not isinstance(name, str) or not name:
        raise ContractError("contract: expected a non-empty contract name")
    version = data.get("version")
    if isinstance(version, int):
        version = str(version)
    if not isinstance(version, str) or not version:
        raise ContractError("version: expected a non-empty version string")
    states = _str_list(data, "states")
    if not states:
        raise ContractError("states: expected at least one state")
    raw_trans = data.get("transitions", [])
    if not isinstance(raw_trans, list) or not raw_trans:
        raise ContractError("transitions: expected a non-empty list")
    transitions: list[SpecTransition] = []
    for i, item in enumerate(raw_trans):
        if not isinstance(item, dict):
            raise ContractError(f"transitions[{i}]: expected a mapping")
        tid = item.get("id") or f"C{i + 1}"
        src = item.get("from")
        dst = item.get("to")
        op = item.get("operation") or item.get("op")
        for label, val in (("id", tid), ("from", src), ("to", dst), ("operation", op)):
            if not isinstance(val, str) or not val:
                raise ContractError(f"transitions[{i}].{label}: expected a non-empty string")
        transitions.append(SpecTransition(tid, src, dst, op))
    return ContractSpec(
        name=name,
        version=version,
        states=states,
        transitions=tuple(transitions),
        provider_ops=_str_list(data, "provider_ops"),
        consumer_ops=_str_list(data, "consumer_ops"),
    )


def load_contract(path: Path) -> ContractSpec:
    try:
        data = load_data(path)
    except SpecTableError as exc:
        raise ContractError(str(exc)) from None
    return parse_contract(data)


def loads_contract(text: str, suffix: str = ".json") -> ContractSpec:
    try:
        data = parse_data(text, suffix=suffix)
    except SpecTableError as exc:
        raise ContractError(str(exc)) from None
    return parse_contract(data)


def verify_contract(
    local: ProtocolSpec,
    contract: ContractSpec,
    *,
    role: str = "peer",
    expected_version: str | None = None,
) -> list[Finding]:
    """Verify a local ProtocolSpec against a shared versioned ContractSpec."""
    findings: list[Finding] = []
    if role not in ROLES:
        return [Finding(local.name, "contract", contract.name,
                        f"role in {ROLES}", role, Status.TOOL_ERROR)]
    if expected_version and contract.version != expected_version:
        findings.append(Finding(
            local.name, "contract", f"{contract.name}:version",
            expected_version, contract.version, Status.COUNTEREXAMPLE,
        ))

    local_states = set(local.states)
    contract_states = set(contract.states)
    for state in sorted(contract_states - local_states):
        findings.append(Finding(
            local.name, "contract", f"{contract.name}:state:{state}",
            f"state {state} declared", "missing", Status.COUNTEREXAMPLE,
        ))

    local_edges = local.edges()
    local_ops = {t.operation for t in local.transitions}
    local_by_src_op: dict[tuple[str, str], set[str]] = {}
    for src, op, dst in local_edges:
        local_by_src_op.setdefault((src, op), set()).add(dst)

    if role == "provider":
        required_ops = set(contract.provider_ops)
    elif role == "consumer":
        required_ops = set(contract.consumer_ops)
    else:
        required_ops = set(contract.provider_ops) | set(contract.consumer_ops)

    for op in sorted(required_ops - local_ops):
        findings.append(Finding(
            local.name, "contract", f"{contract.name}:op:{op}",
            f"{role} operation {op}", "missing", Status.COUNTEREXAMPLE,
        ))

    for t in contract.transitions:
        edge = (t.source, t.operation, t.target)
        if role == "consumer" and contract.consumer_ops and t.operation not in contract.consumer_ops:
            continue
        if role == "provider" and contract.provider_ops and t.operation not in contract.provider_ops:
            continue
        if edge not in local_edges:
            targets = sorted(local_by_src_op.get((t.source, t.operation), set()))
            actual = f"targets {','.join(targets)}" if targets else "missing edge"
            findings.append(Finding(
                local.name, "contract", f"{contract.name}:{t.id}",
                f"{t.source} -[{t.operation}]-> {t.target}", actual, Status.COUNTEREXAMPLE,
            ))

    return findings


def compare_peer_specs(
    provider: ProtocolSpec,
    consumer: ProtocolSpec,
    contract: ContractSpec,
    *,
    expected_version: str | None = None,
) -> list[Finding]:
    """Verify both sides of a cross-repo contract and check consumer-to-provider compatibility."""
    findings = verify_contract(provider, contract, role="provider", expected_version=expected_version)
    findings.extend(verify_contract(consumer, contract, role="consumer", expected_version=expected_version))

    provider_edges = provider.edges()
    contract_ops = {t.operation for t in contract.transitions}
    for src, op, dst in sorted(consumer.edges()):
        if op in contract_ops and (src, op, dst) not in provider_edges:
            findings.append(Finding(
                consumer.name, "contract", f"{contract.name}:peer_edge",
                f"provider supports {src} -[{op}]-> {dst}",
                f"missing from provider {provider.name}", Status.COUNTEREXAMPLE,
            ))
    return findings
