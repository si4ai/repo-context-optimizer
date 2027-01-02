"""canonical ProtocolSpec: states, transitions, invariants and checks."""
from __future__ import annotations

from dataclasses import dataclass, field

EXPECTATIONS = ("pass", "violation")


@dataclass(frozen=True)
class SpecTransition:
    """One modeled transition with a stable id and its code anchors."""

    id: str
    source: str
    target: str
    operation: str
    anchors: tuple[str, ...] = ()


@dataclass(frozen=True)
class Check:
    """One model check and the result it must produce."""

    id: str
    expect: str = "pass"
    kind: str = "auto"  # auto, safety or liveness: how the verifier searches


@dataclass(frozen=True)
class ProtocolSpec:
    """The canonical intermediate form every backend extracts and every checker reads."""

    name: str
    states: tuple[str, ...] = ()
    transitions: tuple[SpecTransition, ...] = field(default_factory=tuple)
    invariants: tuple[str, ...] = ()
    checks: tuple[Check, ...] = field(default_factory=tuple)

    def transition(self, transition_id: str) -> SpecTransition | None:
        for t in self.transitions:
            if t.id == transition_id:
                return t
        return None

    def edges(self) -> frozenset[tuple[str, str, str]]:
        """(from, operation, to) edges, for trace replay and edge coverage."""
        return frozenset((t.source, t.operation, t.target) for t in self.transitions)
