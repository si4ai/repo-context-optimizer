"""Runtime JSONL trace replay and model-edge coverage reporting.

Replays metadata-only JSONL traces (schema rco.conform.trace/1) against the
canonical ProtocolSpec. Fails on unknown operations, forbidden transitions,
missing events (entity state discontinuity or terminal state mismatch),
malformed/forbidden trace fields, or empty traces. Reports model-edge coverage
and supports optional gating on newly uncovered edges or a minimum coverage
threshold.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from rco.conform import traces
from rco.conform.results import Finding, Status
from rco.conform.spec import ProtocolSpec
from rco.core import reader, textio
from rco.core.output import Exit, UsageError, write_atomic

Edge = tuple[str, str, str]
COVERAGE_SCHEMA = "rco.conform.coverage/1"


@dataclass
class ReplayResult:
    """result of replaying runtime trace events against a spec."""

    protocol: str
    events: int = 0
    entities: int = 0
    model_edges: frozenset[Edge] = frozenset()
    covered_edges: frozenset[Edge] = frozenset()
    uncovered_edges: frozenset[Edge] = frozenset()
    newly_uncovered_edges: frozenset[Edge] = frozenset()
    findings: list[Finding] = field(default_factory=list)

    @property
    def coverage_pct(self) -> float:
        if not self.model_edges:
            return 100.0
        return round(100.0 * len(self.covered_edges) / len(self.model_edges), 2)

    @property
    def ok(self) -> bool:
        return not self.findings

    def to_dict(self) -> dict:
        return {
            "schema": COVERAGE_SCHEMA,
            "protocol": self.protocol,
            "ok": self.ok,
            "events": self.events,
            "entities": self.entities,
            "coverage_pct": self.coverage_pct,
            "model_edges": [list(e) for e in sorted(self.model_edges)],
            "covered_edges": [list(e) for e in sorted(self.covered_edges)],
            "uncovered_edges": [list(e) for e in sorted(self.uncovered_edges)],
            "newly_uncovered_edges": [list(e) for e in sorted(self.newly_uncovered_edges)],
            "failures": [f.to_dict() for f in self.findings],
        }

    def markdown(self) -> str:
        lines = [f.markdown() for f in self.findings]
        lines.append(
            f"# {self.protocol}: edge coverage {self.coverage_pct:.2f}% "
            f"({len(self.covered_edges)}/{len(self.model_edges)} edges, "
            f"{self.events} events, {self.entities} entities)"
        )
        if self.uncovered_edges:
            lines.append("uncovered edges:")
            for src, op, dst in sorted(self.uncovered_edges):
                lines.append(f"- {src} -[{op}]-> {dst}")
        return "\n".join(lines) + "\n"


def load_baseline_coverage(path: Path) -> frozenset[Edge]:
    """Load covered edges from a previous coverage JSON report."""
    text = textio.decode_outside(reader.read_file(path))
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise UsageError(f"baseline coverage {path}: invalid JSON ({exc})") from None
    if not isinstance(data, dict) or not isinstance(data.get("covered_edges"), list):
        raise UsageError(f"baseline coverage {path}: expected object with covered_edges list")
    edges: set[Edge] = set()
    for item in data["covered_edges"]:
        if not isinstance(item, list) or len(item) != 3 or not all(isinstance(x, str) for x in item):
            raise UsageError(f"baseline coverage {path}: each edge must be [from, op, to]")
        edges.add((item[0], item[1], item[2]))
    return frozenset(edges)


def replay_events(
    spec: ProtocolSpec,
    events: Sequence[dict],
    *,
    initial_states: Iterable[str] | None = None,
    final_states: Mapping[str, str] | None = None,
    baseline_covered: Iterable[Edge] | None = None,
    gate_new_uncovered: bool = False,
    min_coverage: float | None = None,
) -> ReplayResult:
    """Replay parsed metadata-only trace events against spec and compute edge coverage."""
    model_edges = spec.edges()
    allowed_ops = {t.operation for t in spec.transitions}
    initials = frozenset(initial_states) if initial_states else None
    proto_events = [e for e in events if e.get("protocol") == spec.name]

    findings: list[Finding] = []
    if not proto_events:
        findings.append(Finding(
            spec.name, "trace", "empty", "at least one trace event",
            f"0 events for protocol {spec.name}", Status.COUNTEREXAMPLE,
        ))
        return ReplayResult(
            protocol=spec.name,
            events=0,
            entities=0,
            model_edges=model_edges,
            covered_edges=frozenset(),
            uncovered_edges=model_edges,
            findings=findings,
        )

    entity_state: dict[str, str] = {}
    covered: set[Edge] = set()

    for idx, event in enumerate(proto_events, 1):
        entity = str(event["entity"])
        op = str(event["op"])
        before = str(event["before"])
        after = str(event["after"])
        edge: Edge = (before, op, after)

        if entity in entity_state:
            prev = entity_state[entity]
            if before != prev:
                findings.append(Finding(
                    spec.name, "trace", f"{entity}#{idx}",
                    f"before == {prev}", f"before == {before} (missing event)",
                    Status.COUNTEREXAMPLE,
                ))
        elif initials is not None and before not in initials:
            findings.append(Finding(
                spec.name, "trace", f"{entity}#{idx}",
                f"initial state in {sorted(initials)}", f"started at {before} (missing event)",
                Status.COUNTEREXAMPLE,
            ))

        if op not in allowed_ops:
            findings.append(Finding(
                spec.name, "trace", f"{entity}:{op}",
                "declared operation", f"unknown op {op}", Status.COUNTEREXAMPLE,
            ))
        elif edge not in model_edges:
            findings.append(Finding(
                spec.name, "trace", f"{entity}:{op}",
                "allowed model edge", f"{before} -[{op}]-> {after}", Status.COUNTEREXAMPLE,
            ))
        else:
            covered.add(edge)

        entity_state[entity] = after

    if final_states:
        for entity, stored in sorted(final_states.items()):
            replayed = entity_state.get(entity)
            if replayed is None:
                findings.append(Finding(
                    spec.name, "trace", f"{entity}:state",
                    f"trace events ending at {stored}", "no events (missing event)",
                    Status.COUNTEREXAMPLE,
                ))
            elif replayed != stored:
                findings.append(Finding(
                    spec.name, "trace", f"{entity}:state",
                    f"stored state {stored}", f"replayed state {replayed} (missing event)",
                    Status.COUNTEREXAMPLE,
                ))

    covered_frozen = frozenset(covered)
    uncovered = model_edges - covered_frozen
    newly_uncovered: frozenset[Edge] = frozenset()
    if baseline_covered is not None:
        base_set = frozenset(baseline_covered) & model_edges
        newly_uncovered = base_set - covered_frozen
        if gate_new_uncovered:
            for src, op, dst in sorted(newly_uncovered):
                findings.append(Finding(
                    spec.name, "coverage", f"{src}-[{op}]->{dst}",
                    "covered edge (baseline)", "newly uncovered", Status.COUNTEREXAMPLE,
                ))

    result = ReplayResult(
        protocol=spec.name,
        events=len(proto_events),
        entities=len(entity_state),
        model_edges=model_edges,
        covered_edges=covered_frozen,
        uncovered_edges=uncovered,
        newly_uncovered_edges=newly_uncovered,
        findings=findings,
    )
    if min_coverage is not None and result.coverage_pct < min_coverage:
        result.findings.append(Finding(
            spec.name, "coverage", "edge_coverage",
            f">= {min_coverage:.2f}%", f"{result.coverage_pct:.2f}%", Status.COUNTEREXAMPLE,
        ))
    return result


def replay_text(
    spec: ProtocolSpec,
    text: str,
    *,
    initial_states: Iterable[str] | None = None,
    final_states: Mapping[str, str] | None = None,
    baseline_covered: Iterable[Edge] | None = None,
    gate_new_uncovered: bool = False,
    min_coverage: float | None = None,
) -> ReplayResult:
    """Parse and replay a JSONL trace text against spec; schema errors fail closed."""
    try:
        events = traces.parse_traces(text)
    except traces.TraceError as exc:
        model_edges = spec.edges()
        return ReplayResult(
            protocol=spec.name,
            model_edges=model_edges,
            uncovered_edges=model_edges,
            findings=[Finding(spec.name, "trace", "schema", "valid rco.conform.trace/1 JSONL",
                              str(exc), Status.COUNTEREXAMPLE)],
        )
    return replay_events(
        spec, events,
        initial_states=initial_states,
        final_states=final_states,
        baseline_covered=baseline_covered,
        gate_new_uncovered=gate_new_uncovered,
        min_coverage=min_coverage,
    )


def replay_files(
    spec: ProtocolSpec,
    paths: Sequence[Path],
    *,
    initial_states: Iterable[str] | None = None,
    final_states: Mapping[str, str] | None = None,
    baseline_covered: Iterable[Edge] | None = None,
    gate_new_uncovered: bool = False,
    min_coverage: float | None = None,
) -> ReplayResult:
    """Parse and replay one or more JSONL trace files against spec."""
    all_events: list[dict] = []
    model_edges = spec.edges()
    if not paths:
        return ReplayResult(
            protocol=spec.name,
            model_edges=model_edges,
            uncovered_edges=model_edges,
            findings=[Finding(spec.name, "trace", "files", "at least one trace file",
                              "no trace files", Status.COUNTEREXAMPLE)],
        )
    for path in paths:
        if not path.is_file():
            return ReplayResult(
                protocol=spec.name,
                model_edges=model_edges,
                uncovered_edges=model_edges,
                findings=[Finding(spec.name, "trace", str(path), "trace file exists",
                                  "missing file", Status.TOOL_ERROR)],
            )
        try:
            text = textio.decode_outside(reader.read_file(path))
            all_events.extend(traces.parse_traces(text))
        except traces.TraceError as exc:
            return ReplayResult(
                protocol=spec.name,
                model_edges=model_edges,
                uncovered_edges=model_edges,
                findings=[Finding(spec.name, "trace", path.name, "valid rco.conform.trace/1 JSONL",
                                  str(exc), Status.COUNTEREXAMPLE)],
            )
    return replay_events(
        spec, all_events,
        initial_states=initial_states,
        final_states=final_states,
        baseline_covered=baseline_covered,
        gate_new_uncovered=gate_new_uncovered,
        min_coverage=min_coverage,
    )


def run_cli(
    repo: Path,
    manifest_path: str,
    protocol: str | None,
    trace_paths: Sequence[Path],
    fmt: str,
    out: Path | None,
    *,
    min_coverage: float | None = None,
    baseline_path: Path | None = None,
    gate_new_uncovered: bool = False,
) -> Exit:
    """CLI entry for rco conform replay."""
    from rco.conform import manifest as mf
    from rco.conform.run import default_backends

    mpath = repo / manifest_path
    if not mpath.is_file():
        raise UsageError(f"manifest not found: {manifest_path}")
    try:
        head = mf.loads(textio.decode_outside(reader.read_file(mpath)))
    except mf.ManifestError as exc:
        raise UsageError(f"{manifest_path}: {exc}") from None

    if not protocol:
        if len(head.protocols) == 1:
            protocol = head.protocols[0].name
        else:
            raise UsageError("replay requires --protocol NAME when the manifest has multiple protocols")
    decl = head.protocol(protocol)
    if decl is None:
        raise UsageError(f"--protocol {protocol}: not in {manifest_path}")

    backends = default_backends(repo)
    spec = decl.spec
    if decl.backend and decl.model and (repo / decl.model).is_file():
        backend = backends.get(decl.backend)
        if backend is not None:
            extracted = backend.extract_spec(repo / decl.model)
            spec = ProtocolSpec(
                name=decl.name,
                states=decl.spec.states or extracted.states,
                transitions=decl.spec.transitions or extracted.transitions,
                invariants=decl.spec.invariants or extracted.invariants,
                checks=decl.spec.checks or extracted.checks,
            )

    paths = list(trace_paths) or [repo / p for p in decl.traces]
    baseline = load_baseline_coverage(baseline_path) if baseline_path else None
    effective_min = min_coverage if min_coverage is not None else decl.min_edge_coverage
    effective_gate = gate_new_uncovered or decl.gate_uncovered_edges
    result = replay_files(
        spec, paths,
        initial_states=decl.initial_states or None,
        baseline_covered=baseline,
        gate_new_uncovered=effective_gate,
        min_coverage=effective_min,
    )

    if fmt == "json":
        rendered = json.dumps(result.to_dict(), separators=(",", ":"), sort_keys=True) + "\n"
    else:
        rendered = result.markdown()

    if out is None:
        textio.Output.stdout(rendered)
    else:
        write_atomic(Path(out), textio.encode_outside(rendered))
    return Exit.OK if result.ok else Exit.FINDINGS
