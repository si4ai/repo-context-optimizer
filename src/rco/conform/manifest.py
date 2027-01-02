"""conformance.toml: a strictly declarative manifest.

The manifest maps each protocol to its model, code, state stores, invariants,
tests, concurrency and fault tests, bypass allowlist and fingerprint. It never
names a command: keys or values that would run a shell, eval, or any program
are rejected, as are unknown keys, absolute paths and paths that leave the repo.
"""
from __future__ import annotations

import math
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from rco.conform.spec import EXPECTATIONS, Check, ProtocolSpec, SpecTransition

MODES = ("enforced", "shadow", "legacy")
DEFAULT_MANIFEST = "conformance.toml"

TOP_KEYS = {"version", "protocol", "ci", "contract"}
PROTOCOL_KEYS = {
    "mode", "backend", "model", "code", "state_stores", "invariants", "tests",
    "concurrency_tests", "fault_tests", "bypass_allowlist", "fingerprint",
    "states", "transitions", "checks", "defines", "cc_defines", "memory_gib",
    "traces", "min_edge_coverage", "gate_uncovered_edges", "initial_states",
}
TRANSITION_KEYS = {"id", "from", "to", "operation", "anchors"}
CHECK_KEYS = {
    "id", "expect", "kind", "ltl", "fairness", "non_progress",
    "assertions_only", "cc_defines", "memory_gib",
}
CI_KEYS = {"workflows", "jobs", "include_callers"}
CONTRACT_KEYS = {"version", "role", "protocol", "peer", "spec"}
CONTRACT_ROLES = ("provider", "consumer", "peer")
KINDS = ("auto", "safety", "liveness")
DEFINE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(=[A-Za-z0-9_.+-]+)?$")
LTL_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ALLOW_KEYS = {"path", "reason"}

# keys that would make the manifest execute something
EXEC_KEYS = {
    "command", "commands", "cmd", "run", "exec", "execute", "shell", "script",
    "eval", "argv", "args", "hook", "hooks", "pre", "post", "entrypoint",
    "program", "binary", "interpreter", "subprocess",
}
# values that carry shell syntax
SHELL_VALUE = re.compile(r"(\$\(|\$\{|\x60|\||;|&&|\|\||>|<|\n|\r)")
EXEC_VALUE = re.compile(
    r"^\s*(eval|exec|sh|bash|zsh|cmd|powershell|pwsh|python[0-9.]*|perl|ruby|node)\b(\s|$)",
    re.IGNORECASE,
)
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class ManifestError(ValueError):
    """The manifest is invalid or unsafe; the CLI exits 2."""


@dataclass(frozen=True)
class AllowEntry:
    path: str
    reason: str


@dataclass(frozen=True)
class ProtocolDecl:
    name: str
    mode: str
    backend: str
    model: str
    code: tuple[str, ...] = ()
    state_stores: tuple[str, ...] = ()
    invariants: tuple[str, ...] = ()
    tests: tuple[str, ...] = ()
    concurrency_tests: tuple[str, ...] = ()
    fault_tests: tuple[str, ...] = ()
    bypass_allowlist: tuple[AllowEntry, ...] = ()
    fingerprint: str = ""
    defines: tuple[str, ...] = ()
    cc_defines: tuple[str, ...] = ()
    memory_gib: float | None = None
    traces: tuple[str, ...] = ()
    min_edge_coverage: float | None = None
    gate_uncovered_edges: bool = False
    initial_states: tuple[str, ...] = ()
    spec: ProtocolSpec = field(default_factory=lambda: ProtocolSpec(""))

    @property
    def fault_pairing(self) -> tuple[str, ...]:
        """Concurrency and fault tests paired with this protocol. Matching logical
        transitions does not prove isolation, crash or retry safety."""
        return (*self.concurrency_tests, *self.fault_tests)


@dataclass(frozen=True)
class CiDecl:
    """where the CI trigger lives: workflow files and the job names whose path filter
    decides whether the protocol checks run. Empty means every workflow file."""

    workflows: tuple[str, ...] = ()
    jobs: tuple[str, ...] = ()
    include_callers: bool = False


@dataclass(frozen=True)
class ContractDecl:
    name: str
    version: str
    role: str
    protocol: str
    spec: str
    peer: str = ""


@dataclass(frozen=True)
class Manifest:
    version: int
    protocols: tuple[ProtocolDecl, ...]
    ci: CiDecl = CiDecl()
    contracts: tuple[ContractDecl, ...] = ()

    def contract(self, name: str) -> ContractDecl | None:
        for c in self.contracts:
            if c.name == name:
                return c
        return None

    def protocol(self, name: str) -> ProtocolDecl | None:
        for p in self.protocols:
            if p.name == name:
                return p
        return None


def _where(protocol: str, key: str) -> str:
    return f"protocol.{protocol}.{key}" if protocol else key


def _scan(value: object, where: str) -> None:
    """reject execution keys and shell syntax anywhere in the document."""
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in EXEC_KEYS:
                raise ManifestError(f"{where}.{key}: conformance.toml is declarative; "
                                    "keys that run a command are not allowed")
            _scan(item, f"{where}.{key}" if where else str(key))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _scan(item, f"{where}[{i}]")
    elif isinstance(value, str):
        if SHELL_VALUE.search(value) or EXEC_VALUE.search(value):
            raise ManifestError(f"{where}: shell syntax or a command string is not allowed")


def _unknown(table: dict, allowed: set[str], where: str) -> None:
    extra = sorted(set(table) - allowed)
    if extra:
        raise ManifestError(f"{where}: unknown key(s): {', '.join(extra)}")


def _path(value: object, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise ManifestError(f"{where}: expected a non-empty repo-relative path")
    p = PurePosixPath(value)
    if p.is_absolute() or ".." in p.parts or "\\" in value or re.match(r"^[A-Za-z]:", value):
        raise ManifestError(f"{where}: path must be relative and stay inside the repo: {value}")
    return value


def _paths(table: dict, key: str, protocol: str) -> tuple[str, ...]:
    value = table.get(key, [])
    where = _where(protocol, key)
    if not isinstance(value, list):
        raise ManifestError(f"{where}: expected a list of paths")
    return tuple(_path(v, where) for v in value)


def _strings(table: dict, key: str, protocol: str) -> tuple[str, ...]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ManifestError(f"{_where(protocol, key)}: expected a list of non-empty strings")
    return tuple(value)


def _bool(table: dict, key: str, where: str, default: bool = False) -> bool:
    value = table.get(key, default)
    if not isinstance(value, bool):
        raise ManifestError(f"{where}.{key}: expected a boolean")
    return value


def _memory_gib(table: dict, where: str) -> float | None:
    value = table.get("memory_gib")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ManifestError(f"{where}.memory_gib: expected a positive number")
    out = float(value)
    if not math.isfinite(out) or out <= 0.0:
        raise ManifestError(f"{where}.memory_gib: expected a positive number")
    return out


def _allowlist(table: dict, protocol: str) -> tuple[AllowEntry, ...]:
    value = table.get("bypass_allowlist", [])
    where = _where(protocol, "bypass_allowlist")
    if not isinstance(value, list):
        raise ManifestError(f"{where}: expected a list of {{path, reason}} tables")
    out = []
    for i, item in enumerate(value):
        if not isinstance(item, dict):
            raise ManifestError(f"{where}[{i}]: expected a table with path and reason")
        _unknown(item, ALLOW_KEYS, f"{where}[{i}]")
        reason = item.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ManifestError(f"{where}[{i}]: every allowlist entry needs a reason")
        out.append(AllowEntry(_path(item.get("path"), f"{where}[{i}].path"), reason.strip()))
    return tuple(out)


def _transitions(table: dict, protocol: str) -> tuple[SpecTransition, ...]:
    value = table.get("transitions", [])
    where = _where(protocol, "transitions")
    if not isinstance(value, list):
        raise ManifestError(f"{where}: expected a list of tables")
    out, seen = [], set()
    for i, item in enumerate(value):
        if not isinstance(item, dict):
            raise ManifestError(f"{where}[{i}]: expected a table")
        _unknown(item, TRANSITION_KEYS, f"{where}[{i}]")
        tid = item.get("id")
        if not isinstance(tid, str) or not NAME.match(tid):
            raise ManifestError(f"{where}[{i}].id: expected a stable id")
        if tid in seen:
            raise ManifestError(f"{where}[{i}].id: duplicate transition id {tid}")
        seen.add(tid)
        ends = []
        for key in ("from", "to", "operation"):
            v = item.get(key)
            if not isinstance(v, str) or not v:
                raise ManifestError(f"{where}[{i}].{key}: expected a non-empty string")
            ends.append(v)
        anchors = item.get("anchors", [])
        if not isinstance(anchors, list):
            raise ManifestError(f"{where}[{i}].anchors: expected a list")
        out.append(SpecTransition(tid, ends[0], ends[1], ends[2],
                              tuple(_path_anchor(a, f"{where}[{i}].anchors") for a in anchors)))
    return tuple(out)


def _path_anchor(value: object, where: str) -> str:
    """An anchor is path or path:symbol; the path part stays inside the repo."""
    if not isinstance(value, str) or not value:
        raise ManifestError(f"{where}: expected path or path:symbol")
    path, _, symbol = value.partition(":")
    _path(path, where)
    return value if not symbol else f"{path}:{symbol}"


def _checks(table: dict, protocol: str) -> tuple[Check, ...]:
    value = table.get("checks", [])
    where = _where(protocol, "checks")
    if not isinstance(value, list):
        raise ManifestError(f"{where}: expected a list of tables")
    out = []
    for i, item in enumerate(value):
        item_where = f"{where}[{i}]"
        if not isinstance(item, dict):
            raise ManifestError(f"{item_where}: expected a table")
        _unknown(item, CHECK_KEYS, item_where)
        cid = item.get("id")
        expect = item.get("expect", "pass")
        if not isinstance(cid, str) or not cid:
            raise ManifestError(f"{item_where}.id: expected a non-empty string")
        if expect not in EXPECTATIONS:
            raise ManifestError(f"{item_where}.expect: expected one of {', '.join(EXPECTATIONS)}")
        kind = item.get("kind", "auto")
        if kind not in KINDS:
            raise ManifestError(f"{item_where}.kind: expected one of {', '.join(KINDS)}")
        ltl = item.get("ltl", "")
        if not isinstance(ltl, str) or (ltl and not LTL_NAME.match(ltl)):
            raise ManifestError(f"{item_where}.ltl: expected a valid SPIN claim identifier")
        fairness = _bool(item, "fairness", item_where)
        non_progress = _bool(item, "non_progress", item_where)
        assertions_only = _bool(item, "assertions_only", item_where)
        cc_defs = _defines(item, "", key="cc_defines", where=f"{item_where}.cc_defines")
        mem_gib = _memory_gib(item, item_where)
        out.append(Check(
            cid, expect, kind,
            ltl=ltl,
            fairness=fairness,
            non_progress=non_progress,
            assertions_only=assertions_only,
            cc_defines=cc_defs,
            memory_gib=mem_gib,
        ))
    return tuple(out)


def _protocol(name: str, table: object) -> ProtocolDecl:
    if not NAME.match(name):
        raise ManifestError(f"protocol.{name}: invalid protocol name")
    if not isinstance(table, dict):
        raise ManifestError(f"protocol.{name}: expected a table")
    _unknown(table, PROTOCOL_KEYS, f"protocol.{name}")
    mode = table.get("mode", "shadow")
    if mode not in MODES:
        raise ManifestError(f"protocol.{name}.mode: expected one of {', '.join(MODES)}")
    backend = table.get("backend", "")
    if not isinstance(backend, str) or (backend and not NAME.match(backend)):
        raise ManifestError(f"protocol.{name}.backend: expected a backend name")
    model = table.get("model", "")
    if model:
        model = _path(model, f"protocol.{name}.model")
    if mode == "enforced" and (not backend or not model):
        raise ManifestError(f"protocol.{name}: an enforced protocol needs backend and model")
    fingerprint = table.get("fingerprint", "")
    if not isinstance(fingerprint, str):
        raise ManifestError(f"protocol.{name}.fingerprint: expected a string")
    invariants = _strings(table, "invariants", name)
    spec = ProtocolSpec(name, _strings(table, "states", name), _transitions(table, name),
                        invariants, _checks(table, name))
    min_cov = table.get("min_edge_coverage")
    if min_cov is not None:
        if isinstance(min_cov, bool) or not isinstance(min_cov, (int, float)) or not (0.0 <= float(min_cov) <= 100.0):
            raise ManifestError(f"protocol.{name}.min_edge_coverage: expected a number between 0 and 100")
        min_cov = float(min_cov)
    gate_uncov = table.get("gate_uncovered_edges", False)
    if not isinstance(gate_uncov, bool):
        raise ManifestError(f"protocol.{name}.gate_uncovered_edges: expected a boolean")
    return ProtocolDecl(
        name=name, mode=mode, backend=backend, model=model,
        code=_paths(table, "code", name),
        state_stores=_strings(table, "state_stores", name),
        invariants=invariants,
        tests=_paths(table, "tests", name),
        concurrency_tests=_paths(table, "concurrency_tests", name),
        fault_tests=_paths(table, "fault_tests", name),
        bypass_allowlist=_allowlist(table, name),
        fingerprint=fingerprint,
        defines=_defines(table, name),
        cc_defines=_defines(table, name, key="cc_defines"),
        memory_gib=_memory_gib(table, f"protocol.{name}"),
        traces=_paths(table, "traces", name),
        min_edge_coverage=min_cov,
        gate_uncovered_edges=gate_uncov,
        initial_states=_strings(table, "initial_states", name),
        spec=spec,
    )


def _defines(table: dict, protocol: str, key: str = "defines", where: str | None = None) -> tuple[str, ...]:
    """model or compiler defines, NAME or NAME=VALUE; passed as -DNAME=VALUE, never as a command."""
    value = table.get(key, [])
    loc = where or _where(protocol, key)
    if not isinstance(value, list):
        raise ManifestError(f"{loc}: expected a list of NAME=VALUE strings")
    out = []
    for i, item in enumerate(value):
        if not isinstance(item, str) or not DEFINE.match(item):
            raise ManifestError(f"{loc}[{i}]: expected NAME or NAME=VALUE")
        out.append(item)
    return tuple(out)


def _contract(name: str, table: object, known_protos: set[str]) -> ContractDecl:
    if not NAME.match(name):
        raise ManifestError(f"contract.{name}: invalid contract name")
    if not isinstance(table, dict):
        raise ManifestError(f"contract.{name}: expected a table")
    _unknown(table, CONTRACT_KEYS, f"contract.{name}")
    version = table.get("version")
    if isinstance(version, int) and not isinstance(version, bool):
        version = str(version)
    if not isinstance(version, str) or not version:
        raise ManifestError(f"contract.{name}.version: expected a non-empty version string")
    role = table.get("role", "peer")
    if role not in CONTRACT_ROLES:
        raise ManifestError(f"contract.{name}.role: expected one of {', '.join(CONTRACT_ROLES)}")
    protocol = table.get("protocol")
    if not isinstance(protocol, str) or protocol not in known_protos:
        raise ManifestError(f"contract.{name}.protocol: must name a declared protocol")
    spec_path = _path(table.get("spec"), f"contract.{name}.spec")
    peer = table.get("peer", "")
    if not isinstance(peer, str):
        raise ManifestError(f"contract.{name}.peer: expected a string")
    return ContractDecl(name=name, version=version, role=role, protocol=protocol, spec=spec_path, peer=peer)


def _ci(table: object) -> CiDecl:
    if table is None:
        return CiDecl()
    if not isinstance(table, dict):
        raise ManifestError("ci: expected a table")
    _unknown(table, CI_KEYS, "ci")
    workflows = table.get("workflows", [])
    if not isinstance(workflows, list):
        raise ManifestError("ci.workflows: expected a list of paths")
    jobs = table.get("jobs", [])
    if not isinstance(jobs, list) or not all(isinstance(j, str) and NAME.match(j) for j in jobs):
        raise ManifestError("ci.jobs: expected a list of job names")
    include_callers = _bool(table, "include_callers", "ci", default=False)
    return CiDecl(tuple(_path(w, "ci.workflows") for w in workflows), tuple(jobs), include_callers)


def loads(text: str) -> Manifest:
    """Parse and validate manifest text."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"conformance.toml: invalid TOML: {e}") from None
    _scan(data, "")
    _unknown(data, TOP_KEYS, "conformance.toml")
    version = data.get("version", 1)
    if version != 1:
        raise ManifestError(f"version: unsupported manifest version {version!r}")
    table = data.get("protocol", {})
    if not isinstance(table, dict):
        raise ManifestError("protocol: expected a table of protocols")
    protocols = tuple(_protocol(name, body) for name, body in sorted(table.items()))
    ctable = data.get("contract", {})
    if not isinstance(ctable, dict):
        raise ManifestError("contract: expected a table of contracts")
    known_protos = {p.name for p in protocols}
    contracts = tuple(_contract(name, body, known_protos) for name, body in sorted(ctable.items()))
    return Manifest(int(version), protocols, _ci(data.get("ci")), contracts)
