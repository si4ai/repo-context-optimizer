"""intent-aware repairs of a failed command line, for the rco.error/1 example.

Edit distance alone misreads common mistakes: `--json` means `--format json`, `--base REV`
and `--diff` on `rco tests` mean the positional BASE, `doc-sync` means `rco map --doc-sync`.
Each repair rewrites the caller's own argv, so the example keeps the paths and refs the
caller gave. A repair returns None when it does not apply.
"""
from __future__ import annotations

import argparse
import re
import difflib
import shlex
from pathlib import Path
from typing import Callable, Sequence

# a flag another tool uses for an rco flag or value
FORMAT_FLAGS = {"--json": "json", "--md": "markdown", "--markdown": "markdown"}
FLAG_ALIASES = {"-r": None}  # handled per command below

# a word typed as a command that is really a flag or mode of another command
COMMAND_ALIASES = {
    "doc-sync": ["map", "--doc-sync"], "docsync": ["map", "--doc-sync"],
    "doc-refs": ["map", "--doc-refs"], "preload": ["map", "--preload"],
    "search": ["map", "--search"], "worktree": ["tests", "--worktree"],
    "staged": ["diff", "--staged"], "order": ["merge-check", "--order"],
    "tset": ["tests"], "tsts": ["tests"], "test": ["tests"],
}

# placeholder values in help examples, replaced by a real path or ref of this repo when found
PLACEHOLDERS = ("src/rco/cli.py", "src/rco/extract.py", "src/rco/cli.py:make_parser")


def split_flag(token: str) -> tuple[str, str | None]:
    if token.startswith("-") and "=" in token:
        flag, value = token.split("=", 1)
        return flag, value
    return token, None


def _takes_value(parser: argparse.ArgumentParser | None, flag: str) -> bool:
    if parser is None:
        return False
    for action in parser._actions:
        if flag in action.option_strings:
            return action.nargs != 0 and action.nargs != "?"
    return False


def _is_store_true(parser: argparse.ArgumentParser | None, flag: str) -> bool:
    if parser is None:
        return False
    for action in parser._actions:
        if flag in action.option_strings:
            return isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction))
    return False


def repair_unknown_command(argv: list[str], commands: Sequence[str]) -> tuple[list[str], str] | None:
    if not argv or argv[0] in commands or argv[0].startswith("-"):
        return None
    alias = COMMAND_ALIASES.get(argv[0])
    if alias:
        return [*alias, *argv[1:]], "rco " + " ".join(alias)
    return None


def repair_missing_command(argv: list[str]) -> tuple[list[str], str] | None:
    """`rco --diff`: a flag with no command. Pick the command that owns the flag."""
    if not argv or not argv[0].startswith("-") or argv[0] in ("-h", "--help", "--version"):
        return None
    flag = split_flag(argv[0])[0]
    owner = {"--diff": "diff", "--staged": "diff", "--worktree": "tests", "--for": "map",
             "--doc-sync": "map", "--order": "merge-check", "--onto": "merge-check"}.get(flag)
    if flag in FORMAT_FLAGS:
        return ["map", "--format", FORMAT_FLAGS[flag], *argv[1:]], "--format " + FORMAT_FLAGS[flag]
    if owner is None:
        return None
    if owner == "diff" and flag == "--diff":
        return ["diff", *argv[1:]], "diff"
    return [owner, *argv], owner


def repair_flags(argv: list[str], cmd: str | None, parser: argparse.ArgumentParser | None,
                 options: Sequence[str]) -> tuple[list[str], str] | None:
    """rewrite known semantic mistakes and typos among the flags of argv."""
    out: list[str] = []
    changed: str | None = None
    i = 0
    while i < len(argv):
        token = argv[i]
        flag, inline = split_flag(token)
        if flag in FORMAT_FLAGS and flag not in options:
            out += ["--format", FORMAT_FLAGS[flag]]
            changed = f"--format {FORMAT_FLAGS[flag]}"
            i += 1
            continue
        if cmd in ("tests", "diff") and flag in ("--base", "--since", "--from") :
            value = inline if inline is not None else (argv[i + 1] if i + 1 < len(argv) else "origin/main")
            # BASE is the first positional after the command
            at = out.index(cmd) + 1 if cmd in out else len(out)
            out.insert(at, value)
            changed = "BASE HEAD (positional)"
            i += 1 if inline is not None or i + 1 >= len(argv) else 2
            continue
        if cmd in ("tests", "diff", "suspects") and flag == "--diff" and flag not in options:
            changed = "BASE HEAD (positional)"
            i += 1
            continue
        if cmd in ("tests", "diff") and flag == "-r":
            # grep -r habit: look at the working tree change
            out.append("--worktree")
            changed = "--worktree"
            i += 1
            if i < len(argv) and not argv[i].startswith("-") and Path(argv[i]).exists():
                i += 1
            continue
        if flag.startswith("-") and flag not in options and flag not in ("-h", "--help") and options:
            close = difflib.get_close_matches(flag, list(options), n=1, cutoff=0.6)
            if close:
                repl = close[0] + (f"={inline}" if inline is not None else "")
                out.append(repl)
                changed = close[0]
                i += 1
                continue
        out.append(token)
        i += 1
    if changed is None:
        return None
    return out, changed


def repair_positionals(argv: list[str], cmd: str | None) -> tuple[list[str], str] | None:
    """git-style ranges A..B or A...B, an extra positional, a file given as a commit."""
    if cmd is None:
        return None
    out: list[str] = []
    changed: str | None = None
    for token in argv:
        if not token.startswith("-") and (".." in token) and token != cmd:
            left, _, right = token.replace("...", "..").partition("..")
            out += [left or "HEAD", right or "HEAD"]
            changed = "BASE HEAD (two positionals, not a git range)"
            continue
        out.append(token)
    if changed:
        return out, changed
    return None


def fill_missing_values(argv: list[str], parser: argparse.ArgumentParser | None) -> list[str]:
    """a value-taking flag at the end with no value gets a usable one."""
    if argv and _takes_value(parser, argv[-1]):
        flag = argv[-1]
        value = {"--onto": "origin/main", "--for": "src/rco/cli.py", "--format": "json",
                 "--out": "rco-report.json", "--repo": ".", "--search": "NAME",
                 "--get": "NAME"}.get(flag, "VALUE")
        return [*argv, value]
    return argv


def drop_store_true_value(argv: list[str], parser: argparse.ArgumentParser | None) -> list[str] | None:
    out = []
    changed = False
    for token in argv:
        flag, inline = split_flag(token)
        if inline is not None and _is_store_true(parser, flag):
            out.append(flag)
            changed = True
            continue
        out.append(token)
    return out if changed else None


def quote(argv: Sequence[str]) -> str:
    return "rco " + " ".join(shlex.quote(a) for a in argv)


_WORD = re.compile(r"[\w./:@+~^-]+")


def plain_quote(argv: Sequence[str]) -> str:
    """like quote(), but leaves ~ and ^ unquoted: a shell reads them literally inside a word."""
    return "rco " + " ".join(a if _WORD.fullmatch(a) else shlex.quote(a) for a in argv)


# flags of rco diff and rco tests that take a value, so the value is not read as a commit
RANGE_VALUE_FLAGS = {"--ignore", "--passed", "--os", "--repo", "--format", "--out"}


def _repo_of(argv: Sequence[str]) -> Path:
    for i, a in enumerate(argv):
        if a == "--repo" and i + 1 < len(argv):
            return Path(argv[i + 1])
        if a.startswith("--repo="):
            return Path(a.split("=", 1)[1])
    return Path(".")


def name_range_without_default_branch(example: list[str], argv: Sequence[str]) -> list[str]:
    """`rco diff` and `rco tests` with no BASE take the merge-base with the default branch,
    which fails in a checkout that has no origin/HEAD, main or master (a CI checkout of one
    branch). When the example names no commit and no --staged/--worktree snapshot, and this
    repo has no default branch, name HEAD~1 HEAD so the example runs as written."""
    if not example or example[0] not in ("diff", "tests"):
        return example
    if "--staged" in example or "--worktree" in example:
        return example
    rest = example[1:]
    skip = False
    for a in rest:
        if skip:
            skip = False
            continue
        flag, value = split_flag(a)
        if flag in RANGE_VALUE_FLAGS and value is None:
            skip = True
            continue
        if not a.startswith("-"):
            return example
    from rco.core import gitread
    from rco.core.output import UsageError
    repo = _repo_of(argv)
    try:
        gitread.default_branch(repo)
        return example
    except (UsageError, OSError):
        pass
    try:
        gitread.resolve(repo, "HEAD~1")
        base = "HEAD~1"
    except (UsageError, OSError):
        base = "HEAD"
    return [example[0], base, "HEAD", *rest]
