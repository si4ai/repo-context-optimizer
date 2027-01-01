"""Token ceiling for rco map and rco diff output.

--max-tokens N, or [output] max_tokens in rco.toml, caps the rendered report.
When the report is over the ceiling, stdout (or --out) gets a compact
pointer list instead: Markdown lines of path:line, or a small JSON object
with the same pointers. 0 means no ceiling. With neither the flag nor the
rco.toml setting, the report is unchanged.

Precedence: --max-tokens beats [output] max_tokens. The count is
estimate_tokens of the rendered bytes.
"""
from __future__ import annotations

import argparse
import contextvars
import json
import re
from pathlib import Path

from rco.core import textio
from rco.core.output import UsageError

_limit: contextvars.ContextVar[int | None] = contextvars.ContextVar("rco_max_tokens", default=None)

HELP = ("cap the report at N tokens; when it is larger, print compact path:line "
        "pointers instead (Markdown, or JSON with --format json). "
        "Default: [output] max_tokens in rco.toml, otherwise no cap. "
        "0 disables the cap")

_PATH_LINE = re.compile(
    r"(?<![\w./-])((?:[A-Za-z0-9_.+-]+/)*[A-Za-z0-9_.+-]+\.[A-Za-z0-9_+-]+):(\d+)\b")
_HEADING = re.compile(r"^#{2,4}\s+(\S+)")
_FILEISH = re.compile(r"^(?:[A-Za-z0-9_.+-]+/)*[A-Za-z0-9_.+-]+(?:\.[A-Za-z0-9_+-]+)?$")


def add_flag(p: argparse.ArgumentParser) -> None:
    p.add_argument("--max-tokens", type=int, default=None, metavar="N", help=HELP)


def clear() -> None:
    """Drop any ceiling left by an earlier in-process run."""
    _limit.set(None)


def activate(args: argparse.Namespace) -> None:
    """Set this run's ceiling from --max-tokens, else rco.toml. None or 0: no ceiling."""
    given = getattr(args, "max_tokens", None)
    if given is not None:
        if given < 0:
            raise UsageError("--max-tokens must be 0 or a positive integer")
        _limit.set(None if given == 0 else given)
        return
    _limit.set(_from_toml(Path(getattr(args, "repo", ".") or ".")))


def _from_toml(repo: Path) -> int | None:
    from rco.core import config
    try:
        cfg = config.load(repo)
    except UsageError:
        return None
    n = cfg.max_tokens
    if n is None or n == 0:
        return None
    return n


def apply(data: bytes, fmt: str, report: object | None = None) -> bytes:
    """Return data, or a compact pointer fallback when a ceiling is set and exceeded."""
    limit = _limit.get()
    if limit is None:
        return data
    from rco.core.forest_model import estimate_tokens
    text = textio.decode_outside(data)
    tokens = estimate_tokens(text)
    if tokens <= limit:
        return data
    pointers = _pointers(text, fmt, report)
    return _fallback(pointers, fmt, tokens, limit)


def _pointers(text: str, fmt: str, report: object | None = None) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def add(ptr: str) -> None:
        if ptr and ptr not in seen:
            seen.add(ptr)
            found.append(ptr)

    obj = None
    if report is not None and hasattr(report, "to_obj"):
        try:
            obj = report.to_obj()
        except Exception:
            obj = None
    if obj is None and fmt == "json":
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            obj = None
    if obj is not None:
        _walk(obj, None, add)
    for m in _PATH_LINE.finditer(text):
        add(f"{m.group(1)}:{m.group(2)}")
    if fmt != "json":
        for line in text.splitlines():
            h = _HEADING.match(line)
            if not h:
                continue
            name = h.group(1).strip("`")
            if ("/" in name or "." in name) and _FILEISH.match(name):
                add(name)
    lined = [p for p in found if ":" in p.rsplit("/", 1)[-1]]
    return lined or found


def _walk(obj: object, parent_path: str | None, add) -> None:
    if isinstance(obj, dict):
        path = obj.get("path")
        if not isinstance(path, str) or not path:
            path = parent_path
        lines = obj.get("lines")
        if isinstance(path, str) and path:
            if isinstance(lines, list) and lines and isinstance(lines[0], int):
                add(f"{path}:{lines[0]}")
            elif isinstance(obj.get("path"), str) and obj.get("path"):
                add(path)
        for v in obj.values():
            _walk(v, path if isinstance(path, str) else parent_path, add)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, parent_path, add)


def _fallback(pointers: list[str], fmt: str, tokens: int, limit: int) -> bytes:
    from rco.core.canon import canonical_json
    from rco.core.forest_model import estimate_tokens

    def render(kept: list[str], omitted: int) -> bytes:
        if fmt == "json":
            obj = {
                "max_tokens": limit,
                "omitted": omitted,
                "pointers": kept,
                "tokens": tokens,
                "truncated": True,
            }
            return canonical_json(obj) + b"\n"
        lines = [
            f"# truncated {tokens} tokens > {limit}; path:line pointers (--max-tokens 0: full report)",
        ]
        lines.extend(f"- {p}" for p in kept)
        if omitted:
            lines.append(f"- ... {omitted} more pointers omitted")
        return textio.display_bytes("\n".join(lines) + "\n")

    kept = list(pointers)
    omitted = 0
    out = render(kept, omitted)
    while kept and estimate_tokens(textio.decode_outside(out)) > limit:
        kept.pop()
        omitted += 1
        out = render(kept, omitted)
    return out
