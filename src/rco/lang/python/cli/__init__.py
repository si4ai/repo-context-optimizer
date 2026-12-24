"""CLI commands and flags for argparse-style parsers (tree-contract section 6).

A small static interpreter over the module's ast. It follows parser objects
through assignments, helper calls in the same file, loops over literal
command tables, `sub.choices[NAME]`, and the common "walk every subparser"
helpers that read `parser._actions`. Nothing is imported or run.

Every command, the root and each subcommand, is one top-level COMMAND node
named by its full path (`rco diff`); its options and positionals are FLAG
children. A command or flag name that is not a literal (an unknown registry,
a computed name) appears as `{expr}` and sets `dynamic=1` on its COMMAND.
A file that never names `ArgumentParser` yields no nodes. A subclass of
Command or ReportCommand imported from rco.commands.common is a command named
`rco {name}`: add_arguments fills its flags, and add_shared supplies --repo,
--format and --out unless shared is False. A class whose base is only named
Command is not one.
"""
from __future__ import annotations

from __future__ import annotations

from rco.lang.python.cli.extract import CliExtractor

__all__ = ["CliExtractor"]
