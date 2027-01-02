"""generalized bypass-write scan: writes to declared state stores outside the protocol.

every file the code adapters read is scanned for writes to the protocol's declared
state stores. a write is by the protocol when it sits in an anchored symbol (a
transition anchor path:symbol), or in a file anchored without a symbol. any other
write is a bypass unless the manifest's bypass_allowlist names it with a reason.
an allowlist entry is path or path::symbol. an entry that matches no bypass write
is stale and fails, so the allowlist cannot quietly outlive the code it excused.
new allowlist entries are manifest weakenings against --base (see weaken.py).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from rco.conform import manifest as mf
from rco.conform.adapters import CodeAnchor
from rco.conform.code import adapter_for
from rco.conform.mapping import anchor_index, covered
from rco.conform.results import Finding, Status

SKIP_DIRS = {".git", ".hg", ".venv", "venv", "node_modules", "__pycache__", ".tox", ".mypy_cache",
             ".rco-conform-cache", "tests", "test", "docs", "doc"}


def is_skipped(rel: str) -> bool:
    """True when a repo-relative path sits inside a skipped directory (tests, docs, caches)."""
    return bool(set(PurePosixPath(rel).parts[:-1]) & SKIP_DIRS)


@dataclass(frozen=True)
class BypassWrite:
    path: str
    symbol: str
    line: int


def repo_files(repo: Path) -> list[str]:
    out: list[str] = []
    for base, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            rel = (Path(base) / name).relative_to(repo).as_posix()
            if adapter_for(rel) is not None:
                out.append(rel)
    return out


def writes_in(repo: Path, rel: str, stores: tuple[str, ...]) -> list[CodeAnchor]:
    adapter = adapter_for(rel)
    if adapter is None or not stores:
        return []
    try:
        return adapter.state_writes(repo / rel, stores)
    except (OSError, ValueError):
        return []


def scan(repo: Path, decl: mf.ProtocolDecl, files: list[str] | None = None) -> list[BypassWrite]:
    """every write to the declared stores, with the repo-relative path."""
    if not decl.state_stores:
        return []
    out: list[BypassWrite] = []
    for rel in files if files is not None else repo_files(repo):
        for w in writes_in(repo, rel, decl.state_stores):
            out.append(BypassWrite(rel, w.symbol, w.line))
    return out


def _allow_match(entry: str, w: BypassWrite) -> bool:
    path, sep, symbol = entry.partition("::")
    if path != w.path:
        return False
    return not sep or symbol in ("*", w.symbol) or w.symbol.startswith(symbol + ".")


def check_bypass(repo: Path, decl: mf.ProtocolDecl, files: list[str] | None = None) -> list[Finding]:
    files_anchored, symbols = anchor_index(decl)
    findings: list[Finding] = []
    used: set[int] = set()
    bypasses = [w for w in scan(repo, decl, files) if not covered(files_anchored, symbols, w.path, w.symbol)]
    for w in bypasses:
        allowed = False
        for i, entry in enumerate(decl.bypass_allowlist):
            if _allow_match(entry.path, w):
                used.add(i)
                allowed = True
        if not allowed:
            findings.append(Finding(decl.name, "bypass", f"{w.path}:{w.line} {w.symbol}",
                                    "write to a declared state store inside an anchored symbol",
                                    "unmapped write", Status.COUNTEREXAMPLE))
    for i, entry in enumerate(decl.bypass_allowlist):
        if i not in used:
            findings.append(Finding(decl.name, "allowlist", entry.path,
                                    "allowlist entry matches a bypass write", "stale",
                                    Status.COUNTEREXAMPLE))
    return findings
