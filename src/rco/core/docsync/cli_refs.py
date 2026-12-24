"""Docs -> Code: dead CLI command and flag mentions."""
from __future__ import annotations

from typing import Sequence

from rco.core.doclinks import (
    Index,
    Span,
    _ROOT_SKIP,
    _SUBWORD,
    _word,
    norm,
)

from rco.core.docsync.chunks import _Chunk
from rco.core.docsync.constants import (
    _GENERIC_FLAGS,
    _PLACEHOLDER_CHARS,
    _SHELL_FENCES,
    _SHELL_SEP_RE,
)

def _has_placeholder(tok: str) -> bool:
    return any(ch in tok for ch in _PLACEHOLDER_CHARS) or "..." in tok


def _strip_optional(tok: str) -> tuple[str, bool]:
    """Drop surrounding `[...]` optional syntax; return (inner, was_optional)."""
    if len(tok) >= 2 and tok.startswith("[") and tok.endswith("]"):
        return tok[1:-1], True
    if tok.startswith("["):
        return tok[1:], True
    if tok.endswith("]"):
        return tok[:-1], True
    return tok, False


def _owned_flags(ix: Index, cmd: tuple[str, ...]) -> set[str]:
    """All normalized flags owned by `cmd` or any ancestor prefix of `cmd`."""
    return {
        norm(c.name)
        for cs in ix.flags.values()
        for c in cs
        if tuple(_word(w) for w in c.qn.split()[:-1]) == cmd[:len(c.qn.split()) - 1]
    }


def _dead_cli_refs(chunks: Sequence[_Chunk], ix: Index) -> list[tuple[str, str, Span]]:
    """(name, command, span) for dead CLI subcommands and flags in Markdown docs.

    Checks inline backticks and shell/unspecified code fences only (skips JSON/YAML/Markdown
    fences). Checks flags anywhere in the same command segment, including after positional args
    or other flags, while ignoring angle-bracket placeholders (`<cmd>`) and ellipsis (`...`).
    """
    if not ix.commands:
        return []
    roots_with_subs = {
        k[0] for k in ix.commands
        if len(k) == 1 and any(len(o) > 1 and o[0] == k[0] for o in ix.commands)
    }
    all_roots = {k[0] for k in ix.commands}
    exact_roots = {c.qn.split()[0] for cs in ix.commands.values() for c in cs if c.qn}
    owned_cache: dict[tuple[str, ...], set[str]] = {}
    out: list[tuple[str, str, Span]] = []

    for ch in chunks:
        if ch.fenced and ch.fence_lang not in _SHELL_FENCES:
            continue
        lines = ch.text.split("\n") if ch.fenced else [ch.text]
        for line_off, raw_line in enumerate(lines):
            line = raw_line.strip().replace("\\|", " | ")
            if not line or line.startswith("#"):
                continue
            if ch.fenced and " #" in line:
                line = line.split(" #", 1)[0].rstrip()
            if line.startswith("$ "):
                line = line[2:].strip()
            span = (Span(ch.path, ch.span.start + line_off + 1, ch.span.start + line_off + 1)
                    if ch.fenced else ch.span)
            for seg in _SHELL_SEP_RE.split(line):
                seg = seg.strip()
                if not seg:
                    continue
                raw_toks = seg.split()
                if not raw_toks:
                    continue
                first_raw = raw_toks[0].strip("`'\"")
                first = _word(first_raw)
                if first not in all_roots or (exact_roots and first_raw not in exact_roots):
                    continue

                cmd: tuple[str, ...] = (first,)
                idx = 1
                omitted_sub = False
                unknown_sub = False
                while idx < len(raw_toks):
                    t_raw = raw_toks[idx].strip("`'\",;:")
                    t_clean, was_opt = _strip_optional(t_raw)
                    if not t_clean:
                        idx += 1
                        continue
                    if t_clean == "..." or (t_clean.startswith("<") and t_clean.endswith(">")):
                        if len(cmd) == 1 and first in roots_with_subs:
                            omitted_sub = True
                        break
                    if t_clean.startswith("-"):
                        break
                    if _has_placeholder(t_clean) or "/" in t_clean or "." in t_clean:
                        break
                    cand = cmd + (_word(t_clean),)
                    if cand in ix.commands:
                        cmd = cand
                        idx += 1
                        continue
                    if (len(cmd) == 1 and first in roots_with_subs
                            and not was_opt and _SUBWORD.match(t_clean)):
                        out.append((t_clean, first, span))
                        unknown_sub = True
                    break

                if omitted_sub or unknown_sub:
                    continue
                if cmd not in ix.commands:
                    continue

                owned = owned_cache.get(cmd)
                if owned is None:
                    owned = _owned_flags(ix, cmd)
                    owned_cache[cmd] = owned
                if not owned:
                    continue

                for t_raw in raw_toks[idx:]:
                    t_raw = t_raw.strip("`'\",;:")
                    if t_raw == "--":
                        break
                    t_clean, _ = _strip_optional(t_raw)
                    if not t_clean.startswith("--"):
                        if t_clean == "..." or (t_clean.startswith("<") and t_clean.endswith(">")):
                            if len(cmd) == 1 and first in roots_with_subs:
                                break
                        continue
                    if _has_placeholder(t_clean):
                        continue
                    # Handle slash-separated flag shorthands like --eta/--started/--progress
                    candidates = t_clean.split("/") if "/--" in t_clean else [t_clean]
                    for part in candidates:
                        if not part.startswith("--") or _has_placeholder(part):
                            continue
                        flag = part.split("=", 1)[0].rstrip(".,;:)]}\\")
                        if len(flag) <= 2 or flag.endswith("-"):
                            continue
                        key = norm(flag)
                        if key in _ROOT_SKIP or flag.lower() in _GENERIC_FLAGS:
                            continue
                        if key not in owned:
                            out.append((flag, " ".join(cmd), span))

    return sorted(set(out), key=lambda d: (d[2], d[0], d[1]))
