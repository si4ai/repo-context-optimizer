"""SpecTableAdapter: YAML/JSON state-table backend with zero verifier installs.

Any repository can declare states, transitions, invariants and checks in a JSON
or YAML state-table file and get static mapping, bypass scanning, model checks
and runtime trace replay without installing SPIN or TLC.
"""
from __future__ import annotations

import json
import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from rco.conform.adapters import BackendCapability
from rco.conform.results import CheckResult, Status
from rco.conform.spec import EXPECTATIONS, Check, ProtocolSpec, SpecTransition
from rco.core import reader, textio

SCHEMA_VERSION = 1
DEFAULT_CHECKS = ("valid_states", "reachable", "no_deadlock")
KNOWN_CHECKS = ("valid_states", "reachable", "no_deadlock", "deterministic", "no_forbidden")
TABLE_KEYS = {
    "version", "schema", "name", "states", "initial_states", "terminal_states",
    "transitions", "invariants", "forbidden", "checks",
}


class SpecTableError(ValueError):
    """A state-table file is malformed."""


@dataclass(frozen=True)
class ParsedTable:
    spec: ProtocolSpec
    initial_states: tuple[str, ...]
    terminal_states: tuple[str, ...]
    forbidden: tuple[tuple[str, str, str], ...]


def _parse_scalar(raw: str) -> Any:
    s = raw.strip()
    if not s:
        return ""
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        if s.startswith('"'):
            try:
                return json.loads(s)
            except ValueError:
                return s[1:-1]
        return s[1:-1]
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part) for part in _split_inline(inner)]
    if s.startswith("{") and s.endswith("}"):
        inner = s[1:-1].strip()
        if not inner:
            return {}
        out: dict[str, Any] = {}
        for part in _split_inline(inner):
            k, sep, v = part.partition(":")
            if not sep:
                raise SpecTableError(f"invalid inline mapping item: {part!r}")
            out[str(_parse_scalar(k))] = _parse_scalar(v)
        return out
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~"):
        return None
    if re.match(r"^-?[0-9]+$", s):
        return int(s)
    if re.match(r"^-?[0-9]+\.[0-9]+$", s):
        return float(s)
    return s


def _split_inline(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    depth = 0
    for ch in text:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch in ("[", "{"):
            depth += 1
            buf.append(ch)
        elif ch in ("]", "}"):
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf).strip())
    return parts


def _strip_comment(line: str) -> str:
    quote: str | None = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1].isspace()):
            return line[:i]
    return line


def _parse_yaml_subset(text: str) -> Any:
    """Minimal stdlib YAML subset parser for declarative state tables and contracts."""
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        cleaned = _strip_comment(raw).rstrip()
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        lines.append((indent, cleaned.lstrip(" ")))
    if not lines:
        raise SpecTableError("empty YAML document")

    def parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        if idx >= len(lines):
            return {}, idx
        indent, content = lines[idx]
        if content.startswith("- ") or content == "-":
            return parse_list(idx, indent)
        return parse_map(idx, indent)

    def parse_list(idx: int, list_indent: int) -> tuple[list[Any], int]:
        items: list[Any] = []
        while idx < len(lines):
            indent, content = lines[idx]
            if indent < list_indent:
                break
            if indent > list_indent or not (content.startswith("- ") or content == "-"):
                break
            rest = content[2:].strip() if content.startswith("- ") else ""
            idx += 1
            if not rest:
                if idx < len(lines) and lines[idx][0] > list_indent:
                    val, idx = parse_block(idx, lines[idx][0])
                    items.append(val)
                else:
                    items.append(None)
                continue
            if ":" in rest and not (rest.startswith('"') or rest.startswith("'") or rest.startswith("[") or rest.startswith("{")):
                key, _, val_str = rest.partition(":")
                entry: dict[str, Any] = {}
                key = str(_parse_scalar(key))
                val_str = val_str.strip()
                if val_str:
                    entry[key] = _parse_scalar(val_str)
                elif idx < len(lines) and lines[idx][0] > list_indent:
                    entry[key], idx = parse_block(idx, lines[idx][0])
                else:
                    entry[key] = None
                if idx < len(lines) and lines[idx][0] > list_indent:
                    more, idx = parse_map(idx, lines[idx][0])
                    entry.update(more)
                items.append(entry)
            else:
                items.append(_parse_scalar(rest))
        return items, idx

    def parse_map(idx: int, map_indent: int) -> tuple[dict[str, Any], int]:
        mapping: dict[str, Any] = {}
        while idx < len(lines):
            indent, content = lines[idx]
            if indent < map_indent:
                break
            if indent > map_indent:
                raise SpecTableError(f"unexpected indentation near {content!r}")
            if content.startswith("- ") or content == "-":
                break
            key, sep, val_str = content.partition(":")
            if not sep:
                raise SpecTableError(f"expected key: value near {content!r}")
            key = str(_parse_scalar(key))
            val_str = val_str.strip()
            idx += 1
            if val_str:
                mapping[key] = _parse_scalar(val_str)
            elif idx < len(lines) and lines[idx][0] > map_indent:
                mapping[key], idx = parse_block(idx, lines[idx][0])
            else:
                mapping[key] = None
        return mapping, idx

    value, _ = parse_block(0, lines[0][0])
    return value


def load_data(path: Path) -> dict[str, Any]:
    """Load a JSON or YAML mapping from disk without requiring external packages."""
    text = textio.decode_outside(reader.read_file(path))
    return parse_data(text, suffix=path.suffix.lower())


def parse_data(text: str, suffix: str = ".json") -> dict[str, Any]:
    """Parse JSON or YAML text into a mapping."""
    if suffix == ".json" or text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise SpecTableError(f"invalid JSON: {exc}") from None
    else:
        try:
            import yaml  # type: ignore[import-not-found]
            data = yaml.safe_load(text)
        except ImportError:
            data = _parse_yaml_subset(text)
        except Exception as exc:  # noqa: BLE001
            raise SpecTableError(f"invalid YAML: {exc}") from None
    if not isinstance(data, dict):
        raise SpecTableError("expected a top-level mapping")
    return data


def _str_list(data: dict[str, Any], key: str) -> tuple[str, ...]:
    raw = data.get(key)
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(v, str) and v for v in raw):
        raise SpecTableError(f"{key}: expected a list of non-empty strings")
    return tuple(raw)


def parse_table(data: dict[str, Any], default_name: str = "") -> ParsedTable:
    extra = sorted(set(data) - TABLE_KEYS)
    if extra:
        raise SpecTableError(f"unknown key(s): {', '.join(extra)}")
    version = data.get("version", SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        raise SpecTableError(f"unsupported version {version!r}; expected {SCHEMA_VERSION}")
    name = data.get("name") or default_name
    if not isinstance(name, str) or not name:
        raise SpecTableError("name: expected a non-empty protocol name")
    states = _str_list(data, "states")
    if not states:
        raise SpecTableError("states: expected at least one state")
    initial = _str_list(data, "initial_states") or (states[0],)
    terminal = _str_list(data, "terminal_states")
    invariants = _str_list(data, "invariants")

    raw_trans = data.get("transitions", [])
    if not isinstance(raw_trans, list):
        raise SpecTableError("transitions: expected a list of transition mappings")
    transitions: list[SpecTransition] = []
    seen_ids: set[str] = set()
    for i, item in enumerate(raw_trans):
        if not isinstance(item, dict):
            raise SpecTableError(f"transitions[{i}]: expected a mapping")
        tid = item.get("id") or f"T{i + 1}"
        if not isinstance(tid, str) or not tid:
            raise SpecTableError(f"transitions[{i}].id: expected a non-empty string")
        if tid in seen_ids:
            raise SpecTableError(f"transitions[{i}].id: duplicate transition id {tid}")
        seen_ids.add(tid)
        src = item.get("from")
        dst = item.get("to")
        op = item.get("operation") or item.get("op")
        for label, val in (("from", src), ("to", dst), ("operation", op)):
            if not isinstance(val, str) or not val:
                raise SpecTableError(f"transitions[{i}].{label}: expected a non-empty string")
        raw_anchors = item.get("anchors", [])
        if not isinstance(raw_anchors, list) or not all(isinstance(a, str) and a for a in raw_anchors):
            raise SpecTableError(f"transitions[{i}].anchors: expected a list of strings")
        transitions.append(SpecTransition(tid, src, dst, op, tuple(raw_anchors)))

    raw_forbidden = data.get("forbidden", [])
    if not isinstance(raw_forbidden, list):
        raise SpecTableError("forbidden: expected a list of mappings")
    forbidden: list[tuple[str, str, str]] = []
    for i, item in enumerate(raw_forbidden):
        if not isinstance(item, dict):
            raise SpecTableError(f"forbidden[{i}]: expected a mapping")
        src = item.get("from")
        dst = item.get("to")
        op = item.get("operation") or item.get("op") or "*"
        if not isinstance(src, str) or not src or not isinstance(dst, str) or not dst or not isinstance(op, str):
            raise SpecTableError(f"forbidden[{i}]: expected from and to strings")
        forbidden.append((src, op, dst))

    raw_checks = data.get("checks")
    checks: list[Check] = []
    if raw_checks is None:
        names = list(DEFAULT_CHECKS) + (["no_forbidden"] if forbidden else [])
        checks = [Check(cid, "pass", "safety") for cid in names]
    else:
        if not isinstance(raw_checks, list):
            raise SpecTableError("checks: expected a list of mappings")
        for i, item in enumerate(raw_checks):
            if isinstance(item, str):
                checks.append(Check(item, "pass", "safety"))
                continue
            if not isinstance(item, dict):
                raise SpecTableError(f"checks[{i}]: expected a mapping")
            cid = item.get("id")
            expect = item.get("expect", "pass")
            kind = item.get("kind", "safety")
            if not isinstance(cid, str) or not cid:
                raise SpecTableError(f"checks[{i}].id: expected a non-empty string")
            if expect not in EXPECTATIONS:
                raise SpecTableError(f"checks[{i}].expect: invalid expectation {expect!r}")
            checks.append(Check(cid, expect, str(kind)))

    spec = ProtocolSpec(name=name, states=states, transitions=tuple(transitions),
                        invariants=invariants, checks=tuple(checks))
    return ParsedTable(spec=spec, initial_states=initial, terminal_states=terminal,
                       forbidden=tuple(forbidden))


def _run_one_check(parsed: ParsedTable, check: Check) -> CheckResult:
    spec = parsed.spec
    state_set = set(spec.states)
    cid = check.id

    if cid == "valid_states":
        bad: list[str] = []
        for s in parsed.initial_states:
            if s not in state_set:
                bad.append(f"initial:{s}")
        for s in parsed.terminal_states:
            if s not in state_set:
                bad.append(f"terminal:{s}")
        for t in spec.transitions:
            if t.source not in state_set:
                bad.append(f"{t.id}.from:{t.source}")
            if t.target not in state_set:
                bad.append(f"{t.id}.to:{t.target}")
        if bad:
            return CheckResult(spec.name, cid, Status.COUNTEREXAMPLE, check.expect,
                               detail="undeclared states: " + ", ".join(sorted(bad)), exhaustive=True)
        return CheckResult(spec.name, cid, Status.PASS, check.expect, exhaustive=True)

    if cid == "reachable":
        adj: dict[str, list[str]] = {}
        for t in spec.transitions:
            adj.setdefault(t.source, []).append(t.target)
        seen = set(parsed.initial_states) & state_set
        q: deque[str] = deque(sorted(seen))
        while q:
            cur = q.popleft()
            for nxt in adj.get(cur, ()):
                if nxt in state_set and nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        missing = sorted(state_set - seen)
        if missing:
            return CheckResult(spec.name, cid, Status.COUNTEREXAMPLE, check.expect,
                               detail="unreachable states: " + ", ".join(missing), exhaustive=True)
        return CheckResult(spec.name, cid, Status.PASS, check.expect, exhaustive=True)

    if cid == "no_deadlock":
        outgoing = {t.source for t in spec.transitions}
        terminals = set(parsed.terminal_states)
        dead = sorted(s for s in spec.states if s not in terminals and s not in outgoing)
        if dead:
            return CheckResult(spec.name, cid, Status.COUNTEREXAMPLE, check.expect,
                               detail="deadlock states: " + ", ".join(dead), exhaustive=True)
        return CheckResult(spec.name, cid, Status.PASS, check.expect, exhaustive=True)

    if cid == "deterministic":
        seen_pairs: dict[tuple[str, str], str] = {}
        conflicts: list[str] = []
        for t in spec.transitions:
            key = (t.source, t.operation)
            prev = seen_pairs.get(key)
            if prev is not None and prev != t.target:
                conflicts.append(f"{t.source}-[{t.operation}]->({prev}|{t.target})")
            else:
                seen_pairs[key] = t.target
        if conflicts:
            return CheckResult(spec.name, cid, Status.COUNTEREXAMPLE, check.expect,
                               detail="nondeterministic: " + ", ".join(sorted(conflicts)), exhaustive=True)
        return CheckResult(spec.name, cid, Status.PASS, check.expect, exhaustive=True)

    if cid == "no_forbidden":
        hits: list[str] = []
        for t in spec.transitions:
            for f_src, f_op, f_dst in parsed.forbidden:
                if t.source == f_src and t.target == f_dst and (f_op == "*" or t.operation == f_op):
                    hits.append(f"{t.id}:{t.source}-[{t.operation}]->{t.target}")
        if hits:
            return CheckResult(spec.name, cid, Status.COUNTEREXAMPLE, check.expect,
                               detail="forbidden transitions: " + ", ".join(sorted(hits)), exhaustive=True)
        return CheckResult(spec.name, cid, Status.PASS, check.expect, exhaustive=True)

    return CheckResult(spec.name, cid, Status.TOOL_ERROR, check.expect,
                       detail=f"unknown spec_table check {cid!r}", exhaustive=False)


class SpecTableAdapter:
    """YAML/JSON state-table backend implementing ModelBackendAdapter."""

    def capabilities(self) -> BackendCapability:
        return BackendCapability(
            backend="spec_table",
            verifier_version="builtin-1",
            flags=(),
            search_depth=None,
            exhaustive=True,
            exports_traces=True,
        )

    def extract_spec(self, model: Path) -> ProtocolSpec:
        return parse_table(load_data(model), default_name=model.stem).spec

    def run_checks(self, spec: ProtocolSpec, model: Path) -> list[CheckResult]:
        if not model.is_file():
            return [CheckResult(spec.name, "model", Status.TOOL_ERROR,
                                detail="model file missing", exhaustive=False)]
        try:
            parsed = parse_table(load_data(model), default_name=spec.name or model.stem)
        except SpecTableError as exc:
            return [CheckResult(spec.name or model.stem, "parse", Status.TOOL_ERROR,
                                detail=str(exc), exhaustive=False)]
        checks = spec.checks or parsed.spec.checks
        if not checks:
            return [CheckResult(parsed.spec.name, "checks", Status.TOOL_ERROR,
                                detail="no checks declared", exhaustive=False)]
        return [_run_one_check(parsed, c) for c in checks]

    def export_traces(self, spec: ProtocolSpec, model: Path) -> Iterable[dict] | None:
        """Yield synthetic metadata-only trace events covering reachable edges."""
        if not model.is_file():
            return None
        parsed = parse_table(load_data(model), default_name=spec.name or model.stem)
        proto_name = spec.name or parsed.spec.name
        adj: dict[str, list[SpecTransition]] = {}
        for t in parsed.spec.transitions:
            adj.setdefault(t.source, []).append(t)
        events: list[dict] = []
        visited_edges: set[tuple[str, str, str]] = set()
        for idx, start in enumerate(parsed.initial_states):
            q: deque[tuple[str, list[SpecTransition]]] = deque([(start, [])])
            seen_states: set[str] = {start}
            while q:
                cur, path = q.popleft()
                for t in adj.get(cur, ()):
                    edge = (t.source, t.operation, t.target)
                    if edge not in visited_edges:
                        visited_edges.add(edge)
                        entity = f"sim-{idx}-{len(visited_edges)}"
                        for step in (*path, t):
                            events.append({
                                "schema": "rco.conform.trace/1",
                                "protocol": proto_name,
                                "entity": entity,
                                "op": step.operation,
                                "before": step.source,
                                "after": step.target,
                                "reason": step.id,
                            })
                    if t.target not in seen_states:
                        seen_states.add(t.target)
                        q.append((t.target, [*path, t]))
        return events
