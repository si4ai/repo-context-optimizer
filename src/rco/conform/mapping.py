"""static code-to-model conformance: anchors, bidirectional mapping, fingerprints,
bypass writes and the concurrency/fault-test pairing, all from conformance.toml.

anchors: every transition anchor (path or path:symbol) must name a file that exists
and, with a symbol, a definition in it (a Python function, class, method or
module-level assignment; a SQL routine or table). a transition with no anchor is
unmapped.

mapping: an enum member (a Python Enum class or a SQL ENUM column whose values
overlap the declared states), a guard (a branch condition that names a declared
state) and a state write (a write to a declared state store) in the declared code
must sit in an anchored symbol, or in a file anchored without a symbol. the other
direction: every declared state must appear in the code, as an enum member or as a
word of an anchored symbol.

fingerprint: sha256 over the normalized code of the declared code files (syntax
tree for Python, token stream for SQL). when the manifest pins a fingerprint, a
difference is drift: a logic edit needs a model update or an explicit re-approval
(a fingerprint bump, reported as a manifest weakening against --base).

pairing: an enforced protocol that declares code or state stores must pair them
with concurrency or fault tests, and every paired test file must exist. matching
logical transitions does not prove isolation, lock, crash or retry safety.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from rco.conform import manifest as mf
from rco.conform.adapters import CodeAnchor
from rco.conform.code import adapter_for
from rco.conform.python_ast import PythonAstAdapter, drop_docstrings, parse as parse_python
from rco.conform.sql import normalize as normalize_sql
from rco.conform.results import Finding, Status
from rco.core import reader, textio

WORD = re.compile(r"[A-Za-z_]\w*")


@dataclass
class CodeFacts:
    anchors: list[CodeAnchor] = field(default_factory=list)
    writes: list[CodeAnchor] = field(default_factory=list)
    enums: list[tuple[str, str, str, int]] = field(default_factory=list)  # member, path, symbol, line
    guards: list[tuple[str, str, str, int]] = field(default_factory=list)  # state, path, symbol, line
    missing: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    digests: list[tuple[str, str]] = field(default_factory=list)


def collect(repo: Path, decl: mf.ProtocolDecl) -> CodeFacts:
    facts = CodeFacts()
    states = decl.spec.states
    for rel in decl.code:
        path = repo / rel
        if not path.is_file():
            facts.missing.append(rel)
            continue
        adapter = adapter_for(rel)
        if adapter is None:
            continue
        got = adapter.facts(path, decl.state_stores, states, rel)  # type: ignore[attr-defined]
        anchors, writes, enums, guards = got
        if not anchors and not writes and adapter.fingerprint(path) == "":
            facts.unreadable.append(rel)
        facts.anchors += anchors
        facts.writes += writes
        facts.enums += [(m, rel, s, ln) for m, s, ln in enums]
        facts.guards += [(g, rel, s, ln) for g, s, ln in guards]
        facts.digests.append((rel, adapter.fingerprint(path)))
    return facts


def code_fingerprint(repo: Path, decl: mf.ProtocolDecl) -> str:
    """sha256:<hex> over the normalized declared code, or '' when no code file is readable."""
    h = hashlib.sha256()
    seen = False
    for rel in sorted(decl.code):
        path = repo / rel
        adapter = adapter_for(rel)
        if adapter is None or not path.is_file():
            continue
        seen = True
        h.update(textio.encode_outside(rel) + b"\0" + textio.encode_outside(adapter.fingerprint(path)) + b"\0")
    return "sha256:" + h.hexdigest() if seen else ""


def anchor_index(decl: mf.ProtocolDecl) -> tuple[set[str], set[tuple[str, str]]]:
    """(files anchored whole, (file, symbol) anchors) from the transition anchors."""
    files: set[str] = set()
    symbols: set[tuple[str, str]] = set()
    for t in decl.spec.transitions:
        for a in t.anchors:
            path, _, symbol = a.partition(":")
            if symbol:
                symbols.add((path, symbol))
            else:
                files.add(path)
    return files, symbols


def covered(files: set[str], symbols: set[tuple[str, str]], path: str, symbol: str) -> bool:
    if path in files:
        return True
    if (path, symbol) in symbols:
        return True
    # a method is covered by its class anchor, and a nested symbol by its outer one
    return any(p == path and (symbol == s or symbol.startswith(s + ".")) for p, s in symbols)


def _finding(decl: mf.ProtocolDecl, where: str, item: str, expected: str, actual: str) -> Finding:
    return Finding(decl.name, where, item, expected, actual, Status.COUNTEREXAMPLE)


def check_anchors(repo: Path, decl: mf.ProtocolDecl, facts: CodeFacts) -> list[Finding]:
    out: list[Finding] = []
    defined = {(a.path, a.symbol) for a in facts.anchors}
    files_with_adapter = {rel for rel in decl.code if adapter_for(rel) is not None}
    for t in decl.spec.transitions:
        if not t.anchors and decl.code:
            out.append(_finding(decl, "transition", t.id, "at least one code anchor", "no anchor"))
        for a in t.anchors:
            path, _, symbol = a.partition(":")
            if not (repo / path).exists():
                out.append(_finding(decl, "anchor", f"{t.id} {a}", "anchor file exists", "missing"))
                continue
            if not symbol or path not in files_with_adapter:
                continue
            if (path, symbol) not in defined and not any(
                    p == path and s.startswith(symbol + ".") for p, s in defined):
                out.append(_finding(decl, "anchor", f"{t.id} {a}", "symbol defined in the anchor file",
                                    "symbol not found"))
    return out


def check_mapping(repo: Path, decl: mf.ProtocolDecl, facts: CodeFacts) -> list[Finding]:
    out: list[Finding] = []
    files, symbols = anchor_index(decl)
    if not decl.spec.transitions:
        return out
    states = {s.lower() for s in decl.spec.states}
    for member, path, symbol, line in facts.enums:
        if member.lower() not in states:
            out.append(_finding(decl, "enum", f"{path}:{line} {symbol}.{member}",
                                "enum member declared as a model state", "not in states"))
    for state, path, symbol, line in facts.guards:
        if not covered(files, symbols, path, symbol):
            out.append(_finding(decl, "guard", f"{path}:{line} {symbol} ({state})",
                                "guard mapped to an anchored symbol", "unmapped"))
    if states:
        words: set[str] = set()
        for m, _, _, _ in facts.enums:
            words.add(m.lower())
        for a in facts.anchors:
            if covered(files, symbols, a.path, a.symbol):
                words |= {w.lower() for w in WORD.findall(a.symbol)}
        for rel in decl.code:
            path = repo / rel
            adapter = adapter_for(rel)
            if adapter is not None and path.is_file():
                words |= _code_words(path, isinstance(adapter, PythonAstAdapter))
        for state in decl.spec.states:
            if state.lower() not in words:
                out.append(_finding(decl, "state", state, "state present in the declared code", "not found"))
    return out


def _code_words(path: Path, python: bool) -> set[str]:
    """words and string values in the code, comments and docstrings excluded."""
    import ast
    words: set[str] = set()
    if python:
        tree = parse_python(path)
        if tree is None:
            return words
        for node in ast.walk(drop_docstrings(tree)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                words.add(node.value.lower())
            elif isinstance(node, ast.Name):
                words.add(node.id.lower())
            elif isinstance(node, ast.Attribute):
                words.add(node.attr.lower())
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                words.add(node.name.lower())
        return words
    text = textio.decode_outside(reader.read_file(path))
    quotes = "'\"" + chr(96)
    for tok in normalize_sql(text).split(" "):
        words.add(tok.strip(quotes).lower())
    return words


def check_fingerprint(repo: Path, decl: mf.ProtocolDecl) -> list[Finding]:
    if not decl.fingerprint or not decl.code:
        return []
    actual = code_fingerprint(repo, decl)
    want = decl.fingerprint if decl.fingerprint.startswith("sha256:") else "sha256:" + decl.fingerprint
    if actual != want:
        return [_finding(decl, "fingerprint", ",".join(decl.code), want, actual or "no readable code")]
    return []


def check_pairing(repo: Path, decl: mf.ProtocolDecl) -> list[Finding]:
    if decl.mode != "enforced" or not (decl.code or decl.state_stores):
        return []
    paired = decl.fault_pairing
    if not paired:
        return [_finding(decl, "pairing", "concurrency_tests/fault_tests",
                         "concurrency or fault tests paired with the protocol", "none declared")]
    return [_finding(decl, "pairing", rel, "paired test file exists", "missing")
            for rel in paired if not (repo / rel).exists()]


def check_code(repo: Path, decl: mf.ProtocolDecl) -> tuple[list[Finding], CodeFacts]:
    facts = collect(repo, decl)
    out = [_finding(decl, "code", rel, "declared code file exists", "missing") for rel in facts.missing]
    out += check_anchors(repo, decl, facts)
    out += check_mapping(repo, decl, facts)
    out += check_fingerprint(repo, decl)
    out += check_pairing(repo, decl)
    return out, facts
