"""Strict 3-way check results: pass, counterexample, tool_error."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Status(str, Enum):
    PASS = "pass"
    COUNTEREXAMPLE = "counterexample"
    TOOL_ERROR = "tool_error"

    @classmethod
    def parse(cls, value: object) -> "Status":
        """Only the three exact names; anything else is a tool_error, never a pass."""
        for status in cls:
            if value == status.value:
                return status
        return cls.TOOL_ERROR


@dataclass(frozen=True)
class Finding:
    """One failure line: where, which transition or check, expected vs actual."""

    protocol: str
    where: str
    item: str
    expected: str
    actual: str
    status: Status = Status.COUNTEREXAMPLE

    def markdown(self) -> str:
        return (f"- {self.protocol}: {self.where} {self.item}: "
                f"expected {self.expected}, got {self.actual} ({self.status.value})")

    def to_dict(self) -> dict:
        return {"protocol": self.protocol, "where": self.where, "item": self.item,
                "expected": self.expected, "actual": self.actual, "status": self.status.value}


@dataclass(frozen=True)
class CheckResult:
    """The outcome of one model check."""

    protocol: str
    check: str
    status: Status
    expected: str = "pass"
    detail: str = ""
    exhaustive: bool = True

    @property
    def ok(self) -> bool:
        """A check is ok only when the search was exhaustive and the result matches the
        expectation: pass when a pass is expected, counterexample when a violation is
        expected (a mutant that must fail its property)."""
        if not self.exhaustive or self.status is Status.TOOL_ERROR:
            return False
        if self.expected == "violation":
            return self.status is Status.COUNTEREXAMPLE
        return self.status is Status.PASS

    def finding(self) -> Finding | None:
        if self.ok:
            return None
        if not self.exhaustive or self.status is Status.TOOL_ERROR:
            status = Status.TOOL_ERROR
        else:
            status = Status.COUNTEREXAMPLE
        actual = self.status.value if self.exhaustive else f"{self.status.value}, not exhaustive"
        return Finding(self.protocol, "check", self.check, self.expected, actual, status)


@dataclass
class RunSummary:
    """Counts for one conform run."""

    checked: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    passed: int = 0
    failed: int = 0
    tool_errors: int = 0
    bypass: int = 0
    drift: int = 0
    findings: list[Finding] = field(default_factory=list)
