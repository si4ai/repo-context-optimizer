"""versioned out-of-band JSONL: runtime trace events and the conform run record.

trace events carry runtime metadata only: entity key, operation, before and
after enum state, and a reason code. Raw payloads, PII and secrets are rejected.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from rco.conform.results import RunSummary

TRACE_SCHEMA = "rco.conform.trace/1"
RUN_SCHEMA = "rco.conform.run/1"
TRACE_KEYS = {"schema", "protocol", "entity", "op", "before", "after", "reason"}
TRACE_REQUIRED = ("protocol", "entity", "op", "before", "after")
ENUM = __import__("re").compile(r"^[A-Za-z0-9_.:-]{1,128}$")


class TraceError(ValueError):
    """A trace line is malformed or carries data the schema forbids."""


def parse_trace_line(line: str, number: int = 0) -> dict:
    where = f"trace line {number}" if number else "trace line"
    try:
        event = json.loads(line)
    except ValueError:
        raise TraceError(f"{where}: not JSON") from None
    if not isinstance(event, dict):
        raise TraceError(f"{where}: expected a JSON object")
    extra = sorted(set(event) - TRACE_KEYS)
    if extra:
        raise TraceError(f"{where}: field(s) outside the metadata schema: {', '.join(extra)}")
    if event.get("schema", TRACE_SCHEMA) != TRACE_SCHEMA:
        raise TraceError(f"{where}: unsupported schema {event.get('schema')!r}")
    for key in TRACE_REQUIRED:
        value = event.get(key)
        if not isinstance(value, str) or not ENUM.match(value):
            raise TraceError(f"{where}: {key} must be a short enum-like token")
    reason = event.get("reason", "")
    if not isinstance(reason, str) or (reason and not ENUM.match(reason)):
        raise TraceError(f"{where}: reason must be a short reason code")
    return event


def parse_traces(text: str) -> list[dict]:
    """Parse a trace file. An empty trace is an error: it proves nothing."""
    events = [parse_trace_line(line, n) for n, line in enumerate(text.splitlines(), 1) if line.strip()]
    if not events:
        raise TraceError("trace is empty")
    return events


def telemetry_path() -> Path | None:
    """The CLI telemetry destination (default local state file, off, or override)."""
    from rco.measure import telemetry
    return telemetry.telemetry_path()


def run_record(summary: RunSummary, duration_ms: float, exit_code: int) -> dict:
    return {
        "schema": RUN_SCHEMA,
        "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "tool": "rco",
        "cmd": "rco conform",
        "exit_code": int(exit_code),
        "duration_ms": round(float(duration_ms), 2),
        "protocols_checked": list(summary.checked),
        "protocols_skipped": list(summary.skipped),
        "pass": summary.passed,
        "fail": summary.failed,
        "tool_error": summary.tool_errors,
        "bypass": summary.bypass,
        "drift": summary.drift,
    }


def write_run_record(record: dict) -> None:
    """Append the run record; fail open on any I/O error."""
    try:
        path = telemetry_path()
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        from rco.core import textio
        textio.Output.write_file(path, textio.json_bytes(record, separators=(",", ":"), sort_keys=True) + b"\n",
                                append=True)
    except Exception:  # noqa: BLE001 - telemetry never changes the result
        pass
