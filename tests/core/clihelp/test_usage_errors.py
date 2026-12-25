"""zero-skill CLI errors: every usage error keeps its first stderr line and adds one JSON line that
lists valid_options, the closest match and an example fix."""
from __future__ import annotations


import json

import pytest

from rco import cli
from rco.core.output import Exit



def _error(capsys, argv):
    assert cli.main(argv) == Exit.USAGE, argv
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 2, (argv, lines)
    obj = json.loads(lines[1])
    assert obj["schema"] == "rco.error/1"
    assert obj["error"] == lines[0]
    assert obj["valid_options"], obj
    assert obj["example"].startswith("rco "), obj
    assert obj["help"].endswith("--help"), obj
    return lines[0], obj


@pytest.mark.parametrize("bad,want", [("mpa", "map"), ("forrest", "forest"), ("diffy", "diff"), ("tst", "tests")])
def test_unknown_command_suggests_the_closest(capsys, bad, want):
    argv = [bad, "--for", "x"] if bad == "mpa" else [bad]
    first, obj = _error(capsys, argv)
    assert "invalid choice" in first
    assert obj["did_you_mean"] == want
    assert want in obj["valid_options"] and "map" in obj["valid_options"]
    assert obj["help"] == f"rco {want} --help"


def test_quoted_choices_parse_like_python_310_and_311():
    # Python 3.10 and 3.11 quote each choice; 3.12+ does not.
    from rco.core.clihelp.errors import _choices_from
    assert _choices_from("'tree', 'diff', 'map'") == ["tree", "diff", "map"]
    assert _choices_from("tree, diff, map") == ["tree", "diff", "map"]


def test_unknown_flag_suggests_the_closest_flag_and_a_fixed_command(capsys):
    first, obj = _error(capsys, ["map", "--fro", "x"])
    assert first == "rco: unrecognized arguments: --fro"
    assert obj["did_you_mean"] == "--for"
    assert obj["example"] == "rco map --for x"
    assert "--for" in obj["valid_options"]
    assert obj["command"] == "rco map"


def test_bad_choice_lists_valid_options_and_an_example_with_one(capsys):
    _, obj = _error(capsys, ["map", "--format", "yaml"])
    assert obj["valid_options"] == ["markdown", "md", "json"]
    assert obj["example"].endswith("--format markdown")
    _, obj = _error(capsys, ["tests", "--os", "windws"])
    assert obj["did_you_mean"] == "windows"
    assert obj["example"].endswith("--os windows")


def test_missing_command_lists_the_commands(capsys):
    _, obj = _error(capsys, [])
    assert "map" in obj["valid_options"]
    assert obj["help"] == "rco --help"


def test_missing_positional_names_it_and_gives_an_example(capsys):
    first, obj = _error(capsys, ["merge-check"])
    assert first.startswith("rco merge-check:")
    assert obj["missing"] == ["BRANCH"]
    assert obj["example"] == "rco merge-check my-branch --onto origin/main"


def test_bad_value_names_the_expected_kind(capsys):
    _, obj = _error(capsys, ["map", "--threshold", "abc"])
    assert obj["argument"] == "--threshold"
    assert obj["valid_options"] == ["a number, for example 0.5"]


def test_renamed_command_points_at_the_new_one(capsys):
    first, obj = _error(capsys, ["update"])
    assert "rco map --preload" in first
    assert obj["example"] == "rco map --preload"


def test_runtime_usage_error_gets_the_json_line(capsys):
    first, obj = _error(capsys, ["diff", "nosuchrev", "HEAD"])
    assert first == "rco: not a commit: nosuchrev"
    assert obj["command"] == "rco diff"
    assert "--staged" in obj["valid_options"]


