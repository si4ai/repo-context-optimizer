"""Schema validation and file loading for rco-metrics.json and baselines."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from rco.core import textio
from rco.core.output import UsageError
from rco.measure.metrics.pr import FIELDS, SCHEMA, SIDE_FIELDS


def check(doc: object) -> list[str]:
    """A list of missing or wrong-typed fields; empty when the file is usable.

    `check` accepts only `rco.baseline/1` (card 1396). There is no
    schema-1 compatibility path. The `metrics check` command is gone (card 1399).
    """
    if not isinstance(doc, dict):
        return ["not a JSON object"]
    if doc.get("schema") != "rco.baseline/1":
        if "schema" not in doc:
            return ["missing schema"]
        return [f"schema {doc.get('schema')!r} != 'rco.baseline/1'"]
    return _check_baseline(doc)


def _check_baseline(doc: dict) -> list[str]:
    need = ("schema", "rco_version", "method", "tokenizer", "commits", "summary")
    bad = [f"missing {k}" for k in need if k not in doc]
    commits = doc.get("commits")
    if not isinstance(commits, list):
        if "commits" in doc:
            bad.append("commits not a list")
    else:
        for i, c in enumerate(commits):
            if not isinstance(c, dict):
                bad.append(f"commits[{i}] not an object")
                continue
            if not isinstance(c.get("sha"), str) or not c.get("sha"):
                bad.append(f"commits[{i}].sha not a sha")
            if not isinstance(c.get("tokens"), int):
                bad.append(f"commits[{i}].tokens not an int")
            if not isinstance(c.get("files"), int):
                bad.append(f"commits[{i}].files not an int")
    summary = doc.get("summary")
    if not isinstance(summary, dict):
        if "summary" in doc:
            bad.append("summary not an object")
    else:
        if not isinstance(summary.get("n"), int):
            bad.append("summary.n not an int")
        if not isinstance(summary.get("median_tokens"), (int, float)):
            bad.append("summary.median_tokens not a number")
    if doc.get("method") not in ("rco", "grep") and "method" in doc:
        bad.append(f"method {doc.get('method')!r} is not rco or grep")
    return bad


def _check_schema1(doc: dict) -> list[str]:
    """Fields of a schema-1 metrics document (used by summarize, not `check`)."""
    bad = [f"missing {k}" for k in FIELDS if k not in doc]
    for side in ("without_rco", "with_rco"):
        s = doc.get(side)
        if isinstance(s, dict):
            bad += [f"{side}.{k} not an int" for k in SIDE_FIELDS
                    if not isinstance(s.get(k), int)]
        elif side in doc:
            bad.append(f"{side} not an object")
    if doc.get("schema") != SCHEMA and "schema" in doc:
        bad.append(f"schema {doc.get('schema')!r} != {SCHEMA}")
    return bad


def load_file(path: Path) -> dict:
    """A usable schema-1 document, or UsageError."""
    try:
        text = textio.decode_outside(textio.read_outside(path))
    except OSError as e:
        raise UsageError(f"unreadable metrics {path}: {e}") from None
    if not text.strip():
        raise UsageError(f"unreadable metrics {path}: empty")
    try:
        doc = json.loads(text)
    except ValueError as e:
        raise UsageError(f"unreadable metrics {path}: not JSON: {e}") from None
    bad = _check_schema1(doc)
    if bad:
        raise UsageError(f"unreadable metrics {path}: {bad[0]}")
    return doc
