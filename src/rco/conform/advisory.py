"""Optional shadow-only advisory plugin for rco conform.

Strictly non-blocking: advisory verdicts never affect exit codes, never add
blocking findings, and never decide CI path selection or protocol skips.
Uses a 3-way high-precision profile (accept | reject | grey) and logs
out-of-band JSONL records for evaluation. Fails open on any error.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Sequence

from rco.conform.manifest import ProtocolDecl
from rco.conform.results import Finding
from rco.core import reader, textio

ADVISORY_SCHEMA = "rco.conform.advisory/1"
ENV_MODE = "RCO_CONFORM_CLASSIFIER_MODE"
ENV_LOG = "RCO_CONFORM_SHADOW_LOG"
DEFAULT_ACCEPT = 0.85
DEFAULT_REJECT = 0.15

COMMENT_RE = re.compile(r"(?:#|//|--)(.+)$")
DOCSTRING_RE = re.compile(r"\"\"\"(.*?)\"\"\"|'''(.*?)'''", re.DOTALL)
TOKEN_RE = re.compile(r"[a-z0-9]+")

NEGATION_WORDS = frozenset({
    "allow", "allows", "allowed", "permit", "permits", "skip", "skips",
    "bypass", "bypasses", "ignore", "ignores", "duplicate", "duplicates",
    "dup", "non-monotonic", "stale", "unsafe", "override", "overrides",
})
INVARIANT_NEGATORS = ("no_", "never_", "not_", "prevent_", "forbid_")


@dataclass(frozen=True)
class AdvisoryItem:
    """One non-blocking shadow advisory verdict."""

    kind: str  # invariant_contradiction | mapping_suggestion
    protocol: str
    where: str
    subject: str
    verdict: str  # accept | reject | grey
    score: float
    detail: str
    suggestion: str = ""

    def to_dict(self) -> dict:
        row = {
            "schema": ADVISORY_SCHEMA,
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "kind": self.kind,
            "protocol": self.protocol,
            "where": self.where,
            "subject": self.subject,
            "verdict": self.verdict,
            "score": round(float(self.score), 4),
            "detail": self.detail,
        }
        if self.suggestion:
            row["suggestion"] = self.suggestion
        return row


def resolve_mode(mode: str | None = None) -> str:
    """Resolve shadow mode: shadow (default) or off. Never returns an active/blocking mode."""
    raw = (mode if mode is not None else os.environ.get(ENV_MODE, "shadow")).strip().lower()
    if raw in ("off", "0", "false", "none"):
        return "off"
    return "shadow"


def shadow_log_path(repo: Path) -> Path:
    override = os.environ.get(ENV_LOG, "").strip()
    if override:
        return Path(override)
    dot_rco = repo / ".rco"
    if dot_rco.is_dir():
        return dot_rco / "shadow" / "rco_conform_advisory.jsonl"
    xdg = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base / "rco" / "shadow" / "rco_conform_advisory.jsonl"


def decide_three_way(score: float, *, accept: float = DEFAULT_ACCEPT,
                     reject: float = DEFAULT_REJECT) -> str:
    """High-precision 3-way verdict: accept | reject | grey."""
    if score >= accept:
        return "accept"
    if score <= reject:
        return "reject"
    return "grey"


def _tokens(text: str) -> set[str]:
    return set(TOKEN_RE.findall(text.lower()))


def _extract_comments(text: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        m = COMMENT_RE.search(line)
        if m:
            snippet = m.group(1).strip()
            if snippet:
                found.append((lineno, snippet))
    for m in DOCSTRING_RE.finditer(text):
        body = (m.group(1) or m.group(2) or "").strip()
        if body:
            lineno = text.count("\n", 0, m.start()) + 1
            found.append((lineno, " ".join(body.split())[:240]))
    return found


def _contradiction_score(invariant: str, comment: str) -> float:
    inv_low = invariant.lower()
    negated = any(inv_low.startswith(prefix) for prefix in INVARIANT_NEGATORS)
    stem = inv_low
    for prefix in INVARIANT_NEGATORS:
        if stem.startswith(prefix):
            stem = stem[len(prefix):]
            break
    inv_terms = {t for t in _tokens(stem) if len(t) >= 3}
    if not inv_terms:
        return 0.0
    com_terms = _tokens(comment)
    overlap = len(inv_terms & com_terms) / len(inv_terms)
    if overlap <= 0.0:
        return 0.0
    has_neg_action = bool(com_terms & NEGATION_WORDS)
    if negated and has_neg_action:
        return min(1.0, 0.55 + 0.45 * overlap)
    if not negated and ("bypass" in com_terms or "ignore" in com_terms or "skip" in com_terms):
        return min(1.0, 0.50 + 0.45 * overlap)
    return round(0.10 * overlap, 4)


def check_invariant_contradictions(
    repo: Path,
    decl: ProtocolDecl,
    *,
    scorer: Callable[[str, str], float] | None = None,
) -> list[AdvisoryItem]:
    """Flag comments/docstrings that appear to contradict declared invariants."""
    if not decl.invariants or not decl.code:
        return []
    score_fn = scorer or _contradiction_score
    items: list[AdvisoryItem] = []
    for rel in decl.code:
        path = repo / rel
        if not path.is_file():
            continue
        text = textio.decode_outside(reader.read_file(path))
        for lineno, comment in _extract_comments(text):
            for inv in decl.invariants:
                score = float(score_fn(inv, comment))
                verdict = decide_three_way(score)
                if verdict == "reject":
                    continue
                items.append(AdvisoryItem(
                    kind="invariant_contradiction",
                    protocol=decl.name,
                    where=f"{rel}:{lineno}",
                    subject=inv,
                    verdict=verdict,
                    score=score,
                    detail=comment[:160],
                ))
    return items


def suggest_unmapped_writes(
    decl: ProtocolDecl,
    bypass_findings: Sequence[Finding],
) -> list[AdvisoryItem]:
    """suggest manifest transition anchors for unmapped state writes."""
    items: list[AdvisoryItem] = []
    if not bypass_findings or not decl.spec.transitions:
        return items
    for finding in bypass_findings:
        if finding.where != "bypass":
            continue
        write_tokens = _tokens(finding.item)
        best_id = ""
        best_score = 0.0
        for t in decl.spec.transitions:
            t_tokens = _tokens(f"{t.id} {t.operation} {t.source} {t.target} {' '.join(t.anchors)}")
            if not t_tokens:
                continue
            overlap = len(write_tokens & t_tokens)
            denom = max(1, min(len(write_tokens), len(t_tokens)))
            score = min(1.0, overlap / denom)
            if score > best_score:
                best_score = score
                best_id = t.id
        verdict = decide_three_way(best_score)
        suggestion = (f"add {finding.item} to transition {best_id}.anchors"
                      if best_id and verdict != "reject"
                      else f"add {finding.item} to bypass_allowlist with a reason")
        items.append(AdvisoryItem(
            kind="mapping_suggestion",
            protocol=decl.name,
            where=finding.item,
            subject=best_id or "bypass_allowlist",
            verdict=verdict,
            score=best_score,
            detail=f"unmapped write {finding.item}",
            suggestion=suggestion,
        ))
    return items


def write_shadow_records(repo: Path, items: Sequence[AdvisoryItem]) -> None:
    """Append advisory records to the shadow JSONL log; fail open on any error."""
    if not items:
        return
    try:
        path = shadow_log_path(repo)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = b"".join(
            textio.json_bytes(item.to_dict(), separators=(",", ":"), sort_keys=True) + b"\n"
            for item in items
        )
        textio.Output.write_file(path, payload, append=True)
    except Exception:  # noqa: BLE001 - shadow advisory never changes the result
        pass


def run_shadow(
    repo: Path,
    decl: ProtocolDecl,
    bypass_findings: Sequence[Finding] = (),
    *,
    mode: str | None = None,
    scorer: Callable[[str, str], float] | None = None,
) -> list[AdvisoryItem]:
    """Run optional shadow-only advisory checks. Always fail-open and non-blocking."""
    if resolve_mode(mode) == "off":
        return []
    try:
        items = check_invariant_contradictions(repo, decl, scorer=scorer)
        items.extend(suggest_unmapped_writes(decl, bypass_findings))
        write_shadow_records(repo, items)
        return items
    except Exception:  # noqa: BLE001 - shadow advisory is strictly fail-open
        return []
