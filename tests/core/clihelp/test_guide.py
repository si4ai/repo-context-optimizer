"""zero-skill CLI help: every --help carries when-to-use, examples, defaults and the output
rule."""
from __future__ import annotations


import pytest

from rco import cli
from rco.core.clihelp.guide import GUIDES

COMMANDS = sorted(set(GUIDES) - {"rco"})


def _help(capsys, argv):
    assert cli.main(argv) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize("name", ["rco", *COMMANDS])
def test_every_help_has_guidance_examples_defaults_and_output_rule(capsys, name):
    text = _help(capsys, ["--help"] if name == "rco" else [name, "--help"])
    for heading in ("when to use:", "examples:", "defaults:", "output:", "errors:"):
        assert f"\n{heading}\n" in text, (name, heading)
    examples = text.split("\nexamples:\n", 1)[1].split("\ndefaults:\n", 1)[0].splitlines()
    assert examples and all(ln.startswith("  rco") for ln in examples), (name, examples)
    assert "markdown" in text.split("\noutput:\n", 1)[1].lower() and "JSON" in text.split("\noutput:\n", 1)[1]


def test_top_help_routes_the_workflow_questions(capsys):
    text = _help(capsys, ["--help"])
    for cmd in ("rco map --for FILE...", "rco diff BASE HEAD", "rco tests BASE HEAD",
                "rco map --doc-sync", "rco merge-check BRANCH --onto TARGET", "rco touch SYMBOL..."):
        assert cmd in text, cmd
    assert "map --for FILE...`, `rco map --doc-sync` and `rco touch` print compact Markdown by default" in text


def test_exit_note_stays_in_help(capsys):
    assert "exit codes: 0 ok; exit 1 means contract changes" in _help(capsys, ["diff", "--help"])


def test_help_and_success_print_no_error_json(capsys):
    assert cli.main(["map", "--help"]) == 0
    assert "rco.error/1" not in capsys.readouterr().out
