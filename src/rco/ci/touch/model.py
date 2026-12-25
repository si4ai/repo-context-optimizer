from __future__ import annotations

from dataclasses import dataclass
from rco.ci import affected, nodes

SCHEMA_TOUCH = "rco.touch.v1"


@dataclass(frozen=True, slots=True)
class SymbolDef:
    file: str
    symbol: str
    kind: str
    unit_key: str
    import_path: str | None
    unit: nodes.Unit | None

    def to_obj(self) -> dict:
        return {"file": self.file, "symbol": self.symbol, "kind": self.kind}


@dataclass(frozen=True, slots=True)
class MatchedSymbol:
    query: str
    defn: SymbolDef

    def to_obj(self) -> dict:
        return {"query": self.query, **self.defn.to_obj()}


@dataclass(frozen=True, slots=True)
class AmbiguousSymbol:
    query: str
    candidates: tuple[SymbolDef, ...]

    def to_obj(self) -> dict:
        return {"query": self.query, "candidates": [c.to_obj() for c in self.candidates]}


@dataclass(frozen=True, slots=True)
class TouchCaller:
    """A caller of a planned symbol.

    A Python caller is a unit (symbol is the caller, line is 0). A caller in any
    other language is a reference line, because those extractors record no unit
    line ranges: kind is "reference", symbol is the planned symbol it names, and
    line is where it names it.
    """

    file: str
    symbol: str
    kind: str
    line: int = 0

    def to_obj(self) -> dict:
        obj = {"file": self.file, "symbol": self.symbol, "kind": self.kind}
        if self.line:
            obj["line"] = self.line
        return obj

    def to_markdown(self) -> str:
        if self.line:
            return f"- `{self.file}:{self.line}` ({self.kind} to `{self.symbol}`)"
        return f"- `{self.file}:{self.symbol}` ({self.kind})"


@dataclass(frozen=True)
class TouchResult:
    sha: str
    queries: tuple[str, ...]
    matched: tuple[MatchedSymbol, ...]
    unmatched: tuple[str, ...]
    ambiguous: tuple[AmbiguousSymbol, ...]
    seed_files: tuple[str, ...]
    callers: tuple[TouchCaller, ...]
    files: tuple[str, ...]
    tests: tuple[str, ...]
    all_tests: tuple[str, ...]
    nodes: tuple[str, ...]
    whole: tuple[tuple[str, str], ...]
    run_all: bool
    reasons: tuple[str, ...]
    why: tuple[tuple[str, str], ...]
    cautious: bool = False
