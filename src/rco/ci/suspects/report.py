"""Data models, constants, and report formatting for rco suspects."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from rco.ci import suspect_rules as R
from rco.core.output import Exit, counted

SCHEMA = "rco.suspects/1"
NOTE = ("candidates to read, not a verdict: no finding does not mean safe, and rco cannot see a "
        "well-hidden backdoor or a malicious dependency")
MAX_BYTES = 1_500_000
MAX_SNIPPET = 110
MAX_SCAN_CHARS = 4000
MINIFIED_LINE = 1500
_COMMENT = re.compile(r"^\s*(?:#|//|/\*|\*(?:\s|/|$)|--\s|;|REM\s|<!--)")


@dataclass(frozen=True, slots=True)
class Hit:
    """One rule or check firing on one line (a tag hit has no finding of its own)."""

    line: int
    rule: str
    sign: int
    conf: str
    why: str
    text: str
    tags: frozenset[str] = frozenset()
    cap: str = ""
    keep: bool = False  # a test path does not lower it
    near: tuple[int, ...] = ()  # other lines a combo read, so a diff keeps it when one was added


@dataclass(frozen=True, slots=True)
class Finding:
    path: str
    line: int
    sign: int
    rule: str
    confidence: str
    why: str
    text: str

    def to_obj(self) -> dict:
        return {"path": self.path, "line": self.line, "sign": self.sign, "sign_name": R.SIGNS[self.sign],
                "rule": self.rule, "confidence": self.confidence, "why": self.why, "text": self.text}


@dataclass(frozen=True, slots=True)
class SuspectsReport:
    mode: str                      # "tree" or "diff"
    base: str                      # "" in tree mode
    head: str
    min_confidence: str
    scanned: int
    skipped: int
    findings: tuple[Finding, ...]
    hidden: int                    # findings below min_confidence, not listed
    strict: bool = False
    seconds: float = field(default=0.0, compare=False)

    def to_obj(self) -> dict:
        by_sign = {R.SIGNS[s]: sum(1 for f in self.findings if f.sign == s) for s in R.SIGNS}
        by_conf = {c: sum(1 for f in self.findings if f.confidence == c) for c in ("high", "medium", "low")}
        return {"schema": SCHEMA, "mode": self.mode, "base": self.base, "head": self.head,
                "min_confidence": self.min_confidence, "scanned": self.scanned, "skipped": self.skipped,
                "counts": {"findings": len(self.findings), "hidden_below_min": self.hidden,
                           "by_sign": by_sign, "by_confidence": by_conf},
                "note": NOTE, "findings": [f.to_obj() for f in self.findings]}

    def to_markdown(self) -> str:
        what = f"changes {self.base[:12]}..{self.head[:12]}" if self.mode == "diff" else f"tree {self.head[:12]}"
        out = [f"# rco suspects: {what}", "",
               f"{counted(len(self.findings), 'finding')} at {self.min_confidence} or higher in "
               f"{counted(self.scanned, 'file')} ({self.hidden} lower not shown). {NOTE}.", ""]
        for s, name in R.SIGNS.items():
            rows = [f for f in self.findings if f.sign == s]
            if rows:
                out += [f"## {s} {name}", ""]
                out += [f"- `{f.path}:{f.line}` [{f.confidence}] {f.why}: `{f.text}`" for f in rows]
                out.append("")
        return "\n".join(out).rstrip() + "\n"

    def exit_code(self) -> Exit:
        return Exit.FINDINGS if self.strict and self.findings else Exit.OK


# ------------------------------------------------------------------ the line scan


_CODE_MARKS = frozenset(";{}=")


def _code_marks(line: str) -> float:
    """Share of characters that are code punctuation; a table of names has almost none."""
    return sum(c in _CODE_MARKS for c in line) / max(1, len(line))


def _snippet(text: str, mask: bool) -> str:
    t = " ".join(text.split())
    if mask:
        t = re.sub(r"([\"'])([^\"']{3})[^\"']*([\"'])", r"\1\2...\3", t)
        t = re.sub(r"(AKIA|ghp_|github_pat_|glpat-|xox[abprs]-|sk-|AIza|npm_)\S*", r"\1...", t)
    if len(t) > MAX_SNIPPET:
        t = t[:MAX_SNIPPET - 3] + "..."
    return t


def _is_code(path: str) -> bool:
    from rco.registry import lang_of
    return bool(lang_of(path))
