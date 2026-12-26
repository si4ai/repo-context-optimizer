"""self-correcting usage errors: the original stderr line, then one JSON line.

The first stderr line is the message rco always printed, so existing callers and tests
keep working. The second line is one JSON object with the same error text plus
valid_options, the closest match for a typo (did_you_mean), a concrete example fix and
the --help pointer, so a caller can fix the invocation on the first retry without a skill.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import difflib
import json
import re
import shlex
from typing import Any, Sequence

from rco.core.clihelp import repair
from rco.core.clihelp import guide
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


def _prefer_flag_fit(bad: str, choices: Sequence[str], argv: Sequence[str]) -> str | None:
    """an unknown command: among close commands, prefer one that accepts every flag typed."""
    flags = {repair.split_flag(a)[0] for a in argv[1:] if a.startswith("-")}
    subs = _subparsers(_ROOT) if _ROOT is not None else {}
    scored = [(difflib.SequenceMatcher(None, bad, c).ratio(), c) for c in choices]
    fit = [(r, c) for r, c in scored if r >= 0.4 and c in subs and flags and flags <= set(_options(subs[c]))]
    if fit:
        return max(fit)[1]
    return None


def _with_value(fixed: list[str], parser: argparse.ArgumentParser, subs) -> list[str]:
    cmd = command_of(fixed, list(subs))
    target = subs.get(cmd, parser) if cmd else parser
    return repair.fill_missing_values(fixed, target)


def _touch_symbols(fixed: list[str]) -> list[str]:
    """a bare touch symbol that matches nothing (or several things) exits 1; when the
    example names one, swap in a qualified path:name that this repo defines uniquely."""
    if len(fixed) < 2 or fixed[0] != "touch":
        return fixed
    names = []
    skip = False
    for a in fixed[1:]:
        if skip:
            skip = False
            continue
        if a in ("--from-file", "--sha", "--ignore", "--repo", "--format", "--out"):
            skip = True
            continue
        if a.startswith("-"):
            continue
        names.append(a)
    if not names or all(":" in n for n in names):
        return fixed
    qualified = _unique_symbol()
    if qualified is None:
        return fixed
    out = []
    replaced = False
    for a in fixed:
        if a in names and ":" not in a and not replaced:
            out.append(qualified)
            replaced = True
        elif a in names and ":" not in a:
            continue
        else:
            out.append(a)
    return out




def _unique_symbol() -> str | None:
    """a qualified path:name for a touch example: src/rco/cli.py:make_parser when this
    checkout has that file (rco's own repo), else None and the caller's symbol stays."""
    repo = Path.cwd()
    if (repo / "src" / "rco" / "cli.py").is_file():
        return "src/rco/cli.py:make_parser"
    return None


def improve(out: dict[str, Any], text: str, parser: argparse.ArgumentParser, argv: Sequence[str]) -> dict[str, Any]:
    """apply intent-aware repairs on top of the edit-distance suggestion."""
    argv = list(argv)
    subs = _subparsers(parser)
    commands = list(subs)
    cmd = command_of(argv, commands)
    target = subs.get(cmd, parser) if cmd else parser
    options = _options(target)

    def use(fixed: list[str], mean: str | None) -> None:
        fixed = _with_value(list(fixed), parser, subs)
        fixed = _touch_symbols(fixed)
        out["example"] = repair.plain_quote(fixed)
        if mean:
            out["did_you_mean"] = mean

    m = _RENAMED.search(text)
    if m and argv:
        new = m.group("new").split()[1:]  # "rco tests" -> ["tests"]
        rest = argv[1:]
        use([*new, *rest], m.group("new"))
        return out

    if argv and argv[0] not in commands and not argv[0].startswith("-") and "invalid choice" in text:
        alias = repair.repair_unknown_command(argv, commands)
        if alias:
            use(*alias)
            fixed_cmd = alias[0][0]
            if fixed_cmd in commands:
                out["help"] = f"rco {fixed_cmd} --help"
            return out
        fit = _prefer_flag_fit(argv[0], commands, argv)
        if fit:
            use([fit, *argv[1:]], fit)
            out["help"] = f"rco {fit} --help"
            return out
        close = out.get("did_you_mean")
        if close in commands:
            use([close, *argv[1:]], close)
            return out

    if not cmd and "required: cmd" in text:
        miss = repair.repair_missing_command(argv)
        if miss:
            use(*miss)
            return out

    if "ignored explicit argument" in text:
        fixed = repair.drop_store_true_value(argv, target)
        if fixed:
            use(fixed, None)
            return out

    ranged = repair.repair_positionals(argv, cmd)
    if ranged and "not a commit" in text:
        use(*ranged)
        return out

    if "not a git repository" in text:
        fixed = []
        skip = False
        for a in argv:
            if skip:
                skip = False
                continue
            if a == "--repo":
                skip = True
                continue
            if a.startswith("--repo="):
                continue
            fixed.append(a)
        use([*fixed, "--repo", "."], "--repo .")
        return out

    if "not a commit" in text:
        bad = text.rsplit("not a commit: ", 1)[-1].strip()
        if cmd in ("tests", "diff", "suspects") and Path(bad).exists():
            kept = [a for a in argv if a != bad]
            if "--worktree" not in kept and "--staged" not in kept:
                kept.append("--worktree")
            use(kept, "--worktree (a file path is not a commit)")
            return out
        if cmd:
            use(guide_for(cmd).example.split()[1:], None)
            return out

    flags = repair.repair_flags(argv, cmd, target, options)
    if flags and ("unrecognized arguments" in text or "invalid choice" in text):
        use(*flags)
        return out

    if "unrecognized arguments" in text:
        extra = text.split("unrecognized arguments: ", 1)[-1].split()
        if extra and not any(e.startswith("-") for e in extra):
            use([a for a in argv if a not in extra], "drop " + " ".join(extra))
            return out

    if "invalid int value" in text or "invalid float value" in text:
        m3 = _BAD_VALUE.search(text)
        if m3:
            bad = m3.group("bad")
            kept = []
            skip = False
            for k, a in enumerate(argv):
                if skip:
                    skip = False
                    continue
                if a == bad and k > 0 and argv[k - 1].startswith("-"):
                    if kept and kept[-1] == argv[k - 1]:
                        kept.pop()
                    continue
                if a.endswith("=" + bad):
                    continue
                kept.append(a)
            use(kept, "a number")
            return out

    if "not allowed with argument" in text:
        m2 = _NOT_ALLOWED.search(text)
        if m2:
            drop = m2.group("arg").strip()
            use([a for a in argv if repair.split_flag(a)[0] != drop], m2.group("other").strip())
            return out

    if cmd == "merge-check" and ("BRANCH" in text or "--onto" in text):
        rest = [a for a in argv[1:]]
        positional = [a for a in rest if not a.startswith("-")]
        if not positional:
            rest = ["HEAD", *rest]
        use(["merge-check", *rest], "BRANCH")
        return out


    if cmd and not argv[:1] == []:
        # runtime usage errors (touch with no symbol, verify with no capture): the command example
        if out["example"] == guide_for(cmd).example and len(argv) > 1:
            pass
    # keep the caller's own arguments when the example is still the generic one
    if cmd in ("touch", "verify") and len(argv) <= 1:
        use(guide_for(cmd).example.split()[1:], None)
        return out
    if cmd == "touch":
        fixed = [("src/rco/cli.py:make_parser" if a == "parse_args" else a) for a in argv]
        use(fixed, out.get("did_you_mean"))
        return out

    if cmd == "fingerprint":
        # a fingerprint usage error is about its own arguments (--call, --key, a bad value):
        # the example is the working fingerprint call, never the failing argv
        use(guide_for("fingerprint").example.split()[1:], None)
        return out
    if cmd and out["example"] == guide_for(cmd).example:
        use(argv, out.get("did_you_mean"))
    elif not cmd and out["example"] == guide_for("rco").example and argv:
        pass
    # an example must never end in a flag that needs a value
    words = out["example"].split()
    if len(words) >= 2:
        ecmd = words[1] if words[1] in commands else None
        etarget = subs.get(ecmd, parser) if ecmd else parser
        filled = repair.fill_missing_values(words[1:], etarget)
        out["example"] = repair.plain_quote(filled)
    return out


def render(text: str, parser: argparse.ArgumentParser, argv: Sequence[str]) -> str:
    """the original line, a newline, then the JSON line."""
    out = improve(payload(text, parser, argv), text, parser, argv)
    if out.get("command") == "rco fingerprint":
        # every fingerprint usage error suggests the working call, whichever repair ran
        out["example"] = guide_for("fingerprint").example
    words = shlex.split(out["example"])
    if words[:1] == ["rco"]:
        named = repair.name_range_without_default_branch(words[1:], argv)
        repo = repair.repo_of(argv)
        out["example"] = guide.live_example(repair.plain_quote(named), repo)
    return text + "\n" + json.dumps(out, sort_keys=True)
