"""Numeric signals, sanitized, of one scanned tree, the rco_suspects shadow input.

The same aggregate features the isolated eval export computed for training:
counts of files, bytes, lines, file types, rule hits, findings by confidence
and sign, entropy, and Python AST sizes. A row holds numbers only: no path,
file name, source text or snippet leaves this module.

Two signals came from dataset labels rather than sample bytes:
- slice_files equals flagged_files on every exported training row, so it is
  set to flagged_files here;
- the eco_* one-hot named the sample's package ecosystem. A live tree has no
  such label, so the ecosystem is inferred from its manifest files, and a tree
  with no known manifest gets eco_other.
"""
from __future__ import annotations

import ast
from collections import Counter
import json
import math
import re
from pathlib import Path

from rco.ci import suspect_rules as R
from rco.ci import suspects as S
from rco.core import gitread, textio

MIN_CONF = "medium"

_SCHEMA = json.loads(textio.decode_outside(
    textio.read_outside(Path(__file__).with_name("feature_schema.json"))))
ECOSYSTEMS = tuple(_SCHEMA["ecosystems"])
FILE_TYPES = tuple(_SCHEMA["file_types"])
_EXT = {k: tuple(v) for k, v in _SCHEMA["extensions"].items()}
_MANIFEST_NAMES = frozenset(_SCHEMA["manifest_names"])
_ECO_BY_NAME = _SCHEMA["ecosystem_by_name"]
_ECO_BY_EXT = _SCHEMA["ecosystem_by_extension"]
RULE_IDS = frozenset(_SCHEMA["rule_ids"])

_WORKFLOW = re.compile(r"(?:^|/)(?:\.github/workflows/[^/]+|\.gitlab-ci\.ya?ml|\.circleci/[^/]+|"
                       r"azure-pipelines\.ya?ml|jenkinsfile)$")



def rule_col(rule: str) -> str:
    return "rule_" + rule.replace("-", "_")


def file_type(path: str, is_text: bool) -> str:
    inner = path.split("!/")[-1].lower()
    name = inner.rsplit("/", 1)[-1]
    if _WORKFLOW.search(inner):
        return "workflow"
    if name in _MANIFEST_NAMES:
        return "manifest"
    if not is_text:
        for t in _SCHEMA["binary_type_order"]:
            if name.endswith(_EXT[t]):
                return t
        return "binary"
    for t, exts in _EXT.items():
        if name.endswith(exts):
            return t
    return "other"


def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    n = len(data)
    freq = Counter(data)
    return round(-sum((c / n) * math.log2(c / n) for c in freq.values()), 6)


def _py_ast(text: str) -> tuple[int, int] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    nodes = calls = 0
    for node in ast.walk(tree):
        nodes += 1
        if isinstance(node, ast.Call):
            calls += 1
    return nodes, calls


def ecosystem_of(paths: list[str]) -> str:
    """The ecosystem a tree's manifest files name; the most common one, ties by name."""
    counts: dict[str, int] = {}
    for p in paths:
        name = p.rsplit("/", 1)[-1].lower()
        eco = _ECO_BY_NAME.get(name)
        if eco is None:
            eco = next((e for ext, e in _ECO_BY_EXT.items() if name.endswith(ext)), None)
        if eco is not None:
            counts[eco] = counts.get(eco, 0) + 1
    if not counts:
        return "other"
    return sorted(counts, key=lambda e: (-counts[e], e))[0]


def tree_members(repo: Path, sha: str, skip) -> list[tuple[str, bytes]]:
    """(path, bytes) of every readable file at sha that the suspects scan does not skip."""
    from rco.ci.suspects.runner import matches, readable
    ents = [e for e in readable(gitread.ls_tree(repo, sha)) if not matches(e.path, skip)]
    from rco.core.sources import Sources
    sources = Sources(repo, ents)
    sources.fetch(e.path for e in ents)
    return [(e.path, sources[e.path]) for e in ents]


def sample_features(members: list[tuple[str, bytes]]) -> dict:
    """Numeric features aggregated over the members of one scanned tree."""
    row: dict = {}
    entropies: list[float] = []
    flagged = 0
    for path, data in members:
        row["files"] = row.get("files", 0) + 1
        row["bytes_total"] = row.get("bytes_total", 0) + len(data)
        row["bytes_max"] = max(row.get("bytes_max", 0), len(data))
        text = S.text_of(data)
        ftype = file_type(path, text is not None)
        row[f"ftype_{ftype}"] = row.get(f"ftype_{ftype}", 0) + 1
        if text is None:
            row["binary_files"] = row.get("binary_files", 0) + 1
            continue
        row["text_files"] = row.get("text_files", 0) + 1
        lines = text.split("\n")
        row["lines_total"] = row.get("lines_total", 0) + len(lines)
        row["lines_max"] = max(row.get("lines_max", 0), len(lines))
        row["max_line_len"] = max(row.get("max_line_len", 0), max((len(x) for x in lines), default=0))
        row["tokens_est"] = row.get("tokens_est", 0) + -(-len(text) // 4)
        entropies.append(entropy(data))
        if path.split("!/")[-1].lower().endswith(tuple(_SCHEMA["python_ast_extensions"])):
            got = _py_ast(text)
            if got is None:
                row["py_ast_parse_failed"] = row.get("py_ast_parse_failed", 0) + 1
            else:
                row["py_ast_files"] = row.get("py_ast_files", 0) + 1
                row["py_ast_nodes"] = row.get("py_ast_nodes", 0) + got[0]
                row["py_ast_calls"] = row.get("py_ast_calls", 0) + got[1]
        inner = path.split("!/")[-1]
        hits = S.scan_text(inner, text)
        for h in hits:
            row["hits_total"] = row.get("hits_total", 0) + 1
            col = rule_col(h.rule) if h.rule in RULE_IDS else "rule_other"
            row[col] = row.get(col, 0) + 1
        file_flagged = False
        for f in S.findings_of(inner, hits):
            k = f"findings_{f.confidence}"
            row[k] = row.get(k, 0) + 1
            if 1 <= f.sign <= 11:
                row[f"sign_{f.sign}"] = row.get(f"sign_{f.sign}", 0) + 1
            if R.CONF_ORDER[f.confidence] >= R.CONF_ORDER[MIN_CONF]:
                file_flagged = True
        flagged += file_flagged
    row["flagged_files"] = flagged
    row["slice_files"] = flagged
    row["hit"] = 1 if flagged > 0 else 0
    if entropies:
        row["entropy_mean"] = round(sum(entropies) / len(entropies), 6)
        row["entropy_max"] = max(entropies)
    eco = ecosystem_of([p for p, _ in members])
    for e in ECOSYSTEMS:
        row[f"eco_{e}"] = 1 if e == eco else 0
    return row
