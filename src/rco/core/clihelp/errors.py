"""self-correcting usage errors: the original stderr line, then one JSON line.

The first stderr line is the message rco always printed, so existing callers and tests
keep working. The second line is one JSON object with the same error text plus
valid_options, the closest match for a typo (did_you_mean), a concrete example fix and
the --help pointer, so a caller can fix the invocation on the first retry without a skill.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
from typing import Any, Sequence

from rco.core.clihelp.guide import guide_for

SCHEMA = "rco.error/1"

_ROOT: argparse.ArgumentParser | None = None  # the top-level parser of the current error, for tie-breaks

# Python 3.10 and 3.11 quote each choice in invalid-choice messages; 3.12+ does not.
_INVALID_CHOICE = re.compile(r"argument (?P<arg>[^:]+): invalid choice: '(?P<bad>.*)' \(choose from (?P<choices>.*)\)")
_REQUIRED = re.compile(r"the following arguments are required: (?P<args>.*)")
_UNRECOGNIZED = re.compile(r"unrecognized arguments: (?P<args>.*)")
_BAD_VALUE = re.compile(r"argument (?P<arg>[^:]+): invalid (?P<kind>\w+) value: '(?P<bad>.*)'")
_EXPECTED = re.compile(r"argument (?P<arg>[^:]+): expected (?:at least )?one argument")
_NOT_ALLOWED = re.compile(r"argument (?P<arg>[^:]+): not allowed with argument (?P<other>.*)")
_AMBIGUOUS = re.compile(r"ambiguous option: (?P<bad>\S+) could match (?P<choices>.*)")
_RENAMED = re.compile(r"`rco (?P<old>[a-z-]+)` is gone; use `(?P<new>[^`]+)`")
_VALUE_KINDS = {"float": "a number, for example 0.5", "int": "a whole number, for example 10"}
_QUOTED = re.compile(r"['`]([^'`]+)['`]")


def _choices_from(text: str) -> list[str]:
    return [c.strip().strip("'\"") for c in text.split(",") if c.strip()]


def _options(parser: argparse.ArgumentParser) -> list[str]:
    out: list[str] = []
    for action in parser._actions:
        out.extend(action.option_strings)
    return out


def _subparsers(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    return {}


def command_of(argv: Sequence[str], commands: Sequence[str]) -> str | None:
    """the first argv word that names a command, or None."""
    for a in argv:
        if a in commands:
            return a
    return None


def _closest(bad: str, choices: Sequence[str], argv: Sequence[str] = ()) -> str | None:
    """the closest choice to a typo; on a tie (mpa: map or mcp), prefer the choice that
    accepts a flag the caller already typed, then the choice that shares more letters."""
    bad = bad.split("=", 1)[0]
    got = difflib.get_close_matches(bad, list(choices), n=len(choices), cutoff=0.5)
    if got:
        best = difflib.SequenceMatcher(None, bad, got[0]).ratio()
        tied = [g for g in got if difflib.SequenceMatcher(None, bad, g).ratio() >= best - 1e-9]
        if len(tied) > 1:
            flags = {a.split("=", 1)[0] for a in argv if a.startswith("-")}
            subs = _subparsers(_ROOT) if _ROOT is not None else {}
            fitting = [g for g in tied if g in subs and flags & set(_options(subs[g]))]
            if fitting:
                return fitting[0]
            tied.sort(key=lambda g: -len(set(g) & set(bad)))
        return tied[0]
    # a prefix or a dropped dash: --forr, -for, format
    bare = bad.lstrip("-")
    for c in choices:
        if bare and (c.lstrip("-").startswith(bare) or bare.startswith(c.lstrip("-"))):
            return c
    return None


def _flags_with_choices(parser: argparse.ArgumentParser) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for action in parser._actions:
        if action.choices and action.option_strings:
            for opt in action.option_strings:
                out[opt] = [str(c) for c in action.choices]
    return out


def payload(text: str, parser: argparse.ArgumentParser, argv: Sequence[str]) -> dict[str, Any]:
    """the JSON object for one usage error line `text`."""
    global _ROOT
    _ROOT = parser
    subs = _subparsers(parser)
    cmd = command_of(argv, list(subs))
    target = subs.get(cmd, parser) if cmd else parser
    prog = f"rco {cmd}" if cmd else "rco"
    guide = guide_for(cmd or "rco")
    out: dict[str, Any] = {
        "schema": SCHEMA,
        "error": text,
        "kind": "usage",
        "command": prog,
        "example": guide.example,
        "help": f"{prog} --help",
    }
    body = text.split(": ", 1)[1] if text.startswith(prog + ": ") or text.startswith("rco: ") else text

    m = _RENAMED.search(text)
    if m:
        new_cmd = m.group("new").split()[1] if len(m.group("new").split()) > 1 else "map"
        out["command"] = f"rco {m.group('old')}"
        out["did_you_mean"] = m.group("new")
        out["example"] = m.group("new")
        out["help"] = f"rco {new_cmd} --help"
        out["valid_options"] = list(subs)
        return out

    m = _INVALID_CHOICE.search(body)
    if m:
        choices = _choices_from(m.group("choices"))
        bad = m.group("bad")
        out["argument"] = m.group("arg")
        out["valid_options"] = choices
        close = _closest(bad, choices, argv)
        if close:
            out["did_you_mean"] = close
        if m.group("arg") == "cmd":
            out["help"] = f"rco {close} --help" if close else "rco --help"
            out["example"] = guide_for(close).example if close else guide_for("rco").example
        else:
            pick = close or choices[0]
            arg = m.group("arg")
            out["example"] = f"{guide.example} {arg} {pick}" if arg.startswith("--") else guide.example
        return out

    m = _AMBIGUOUS.search(body)
    if m:
        choices = [c.strip() for c in m.group("choices").split(" or ")]
        choices = [c for part in choices for c in part.split(", ") if c]
        out["argument"] = m.group("bad")
        out["valid_options"] = choices
        out["did_you_mean"] = choices[0] if choices else None
        return out

    m = _REQUIRED.search(body)
    if m:
        missing = [a.strip() for a in m.group("args").split(",")]
        out["missing"] = missing
        if "cmd" in missing:
            out["valid_options"] = list(subs)
            out["help"] = "rco --help"
        else:
            out["valid_options"] = _options(target)
            out["required_options"] = missing
        return out

    m = _UNRECOGNIZED.search(body)
    if m:
        bad = m.group("args").split()
        opts = _options(target)
        out["unrecognized"] = bad
        out["valid_options"] = opts if cmd else list(subs)
        flags = [b for b in bad if b.startswith("-")]
        if flags:
            close = _closest(flags[0], opts)
            if close:
                out["did_you_mean"] = close
                fixed = [close if a == flags[0] else a for a in argv]
                out["example"] = "rco " + " ".join(fixed)
        elif not cmd:
            close = _closest(bad[0], list(subs))
            if close:
                out["did_you_mean"] = close
        return out

    m = _BAD_VALUE.search(body)
    if m:
        out["argument"] = m.group("arg")
        kind = m.group("kind")
        out["argument"] = m.group("arg")
        out["valid_options"] = [_VALUE_KINDS.get(kind, kind)]
        return out

    m = _EXPECTED.search(body) or _NOT_ALLOWED.search(body)
    if m:
        out["argument"] = m.group("arg")
        out["valid_options"] = _options(target)
        return out

    # a runtime usage error (bad rev, bad config, conflicting flags): offer the command's
    # options, the choices of a flag the message names, and a close flag for a typo.
    out["valid_options"] = _options(target) if cmd else list(subs)
    named = _flags_with_choices(target)
    for flag, choices in named.items():
        if flag in text:
            out["valid_options"] = choices
            break
    for word in _QUOTED.findall(text):
        if word.startswith("-"):
            close = _closest(word, _options(target))
            if close and close != word:
                out["did_you_mean"] = close
    if "not a commit" in text or "not a git repository" in text:
        out["kind"] = "path" if "repository" in text else "usage"
    if text.startswith("rco.toml") or "rco.toml:" in text:
        out["kind"] = "config"
    return out


def render(text: str, parser: argparse.ArgumentParser, argv: Sequence[str]) -> str:
    """the original line, a newline, then the JSON line."""
    return text + "\n" + json.dumps(payload(text, parser, argv), sort_keys=True)
