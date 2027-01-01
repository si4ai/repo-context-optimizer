"""Narrow interfaces: model backends (SPIN, TLC, spec tables) and code adapters."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Protocol, runtime_checkable

from rco.conform.results import CheckResult
from rco.conform.spec import ProtocolSpec


@dataclass(frozen=True)
class BackendCapability:
    """What a backend can do, and how it ran (recorded with every result)."""

    backend: str
    verifier_version: str = ""
    flags: tuple[str, ...] = ()
    search_depth: int | None = None
    exhaustive: bool = False
    exports_traces: bool = False


@runtime_checkable
class ModelBackendAdapter(Protocol):
    """A verifier backend. run_checks returns strict 3-way results and fails closed:
    a missing binary, a crash, a depth limit or an empty result is tool_error."""

    def capabilities(self) -> BackendCapability: ...

    def extract_spec(self, model: Path) -> ProtocolSpec: ...

    def run_checks(self, spec: ProtocolSpec, model: Path) -> list[CheckResult]: ...

    def export_traces(self, spec: ProtocolSpec, model: Path) -> Iterable[dict] | None: ...


@dataclass(frozen=True)
class CodeAnchor:
    """A code location a transition or invariant maps to."""

    path: str
    symbol: str = ""
    line: int = 0


@runtime_checkable
class CodeAdapter(Protocol):
    """Language or store extraction for static mapping and bypass scanning."""

    language: str

    def anchors(self, path: Path) -> list[CodeAnchor]: ...

    def state_writes(self, path: Path, stores: tuple[str, ...]) -> list[CodeAnchor]: ...

    def fingerprint(self, path: Path) -> str: ...


class BackendRegistry:
    """backends by name. An unknown backend is not an error here; the caller fails closed."""

    def __init__(self) -> None:
        self._backends: dict[str, ModelBackendAdapter] = {}

    def register(self, name: str, backend: ModelBackendAdapter) -> None:
        self._backends[name] = backend

    def get(self, name: str) -> ModelBackendAdapter | None:
        return self._backends.get(name)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._backends))


BACKENDS = BackendRegistry()
