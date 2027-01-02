"""Output format defaults follow the primary reader, and --md / --json are shorthands for --format.

An agent reads tree, forest, diff, merge-check, suspects, init and tests whole, so they print
Markdown by default (tests as a compact paged summary, card 1682); verify, baseline and
fingerprint are sliced or read by scripts, so they stay JSON by default. Every report command takes --format markdown|md|json and the
shorthands --md and --json.
"""
import json

import pytest

from rco import cli

MD_DEFAULT = {"tree", "forest", "diff", "merge-check", "suspects", "init", "touch", "tests", "conform"}


def _argv(cmd: str, repo) -> list[str]:
    root, base, head = repo
    extra = {
        "diff": [base, head],
        "tests": [base, head],
        "merge-check": [head, "--onto", base],
        "fingerprint": ["--call", "operator:concat", "--key", "a", "--generate", "2"],
        "verify": ["--schema", "missing.sql"],
    }.get(cmd, [])
    return [cmd, *extra, "--repo", str(root)]


def _is_json(text: str) -> bool:
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def test_default_format_follows_the_primary_reader():
    for name, spec in cli.ROUTES.items():
        fmt = [a for a in spec.parser()._actions if "--format" in a.option_strings]
        if not fmt:
            continue
        assert fmt[0].default == ("markdown" if name in MD_DEFAULT else "json"), name


@pytest.mark.parametrize("cmd", ["tree", "forest", "diff", "merge-check", "suspects"])
def test_agent_read_commands_print_markdown_by_default(cmd, repo, capsys):
    argv = _argv(cmd, repo)
    cli.main(argv)
    default = capsys.readouterr().out
    assert default.startswith("# rco ") and not _is_json(default), cmd
    cli.main([*argv, "--md"])
    assert capsys.readouterr().out == default
    cli.main([*argv, "--format", "md"])
    assert capsys.readouterr().out == default
    cli.main([*argv, "--json"])
    short = capsys.readouterr().out
    assert _is_json(short), cmd
    cli.main([*argv, "--format", "json"])
    assert capsys.readouterr().out == short


def test_init_prints_markdown_by_default_and_json_with_json(repo, capsys):
    tmp_path = repo[0]
    cli.main(["init", "--repo", str(tmp_path), "--no-ci"])
    md = capsys.readouterr().out
    assert md.startswith("# rco init") and "`rco.toml`" in md
    cli.main(["init", "--repo", str(tmp_path), "--no-ci", "--json"])
    assert json.loads(capsys.readouterr().out)["schema"] == "rco.init/1"


def test_tests_prints_compact_markdown_by_default_and_json_with_json(repo, capsys):
    argv = _argv("tests", repo)
    cli.main(argv)
    default = capsys.readouterr().out
    assert default.startswith("# rco tests ") and not _is_json(default)
    cli.main([*argv, "--md"])
    assert capsys.readouterr().out == default
    cli.main([*argv, "--json"])
    assert _is_json(capsys.readouterr().out)


@pytest.mark.parametrize("cmd", ["baseline", "fingerprint"])
def test_script_commands_stay_json_by_default_and_take_md(cmd, repo, capsys):
    argv = _argv(cmd, repo)
    cli.main(argv)
    default = capsys.readouterr().out
    assert _is_json(default), cmd
    cli.main([*argv, "--json"])
    assert capsys.readouterr().out == default
    cli.main([*argv, "--md"])
    md = capsys.readouterr().out
    assert not _is_json(md) and md.strip(), cmd


def test_map_slicing_modes_stay_json_and_map_for_takes_the_shorthands(repo, capsys):
    root = repo[0]
    cli.main(["map", "--repo", str(root)])
    assert _is_json(capsys.readouterr().out)
    cli.main(["map", "--list", "--repo", str(root)])
    assert _is_json(capsys.readouterr().out)
    cli.main(["map", "--for", "pkg/a.py", "--repo", str(root)])
    md = capsys.readouterr().out
    assert not _is_json(md)
    cli.main(["map", "--for", "pkg/a.py", "--repo", str(root), "--json"])
    assert _is_json(capsys.readouterr().out)
    cli.main(["map", "--repo", str(root), "--md"])
    assert not _is_json(capsys.readouterr().out)


def test_map_preload_summary_takes_the_json_shorthand(repo, capsys):
    root = repo[0]
    cli.main(["map", "--preload", "--repo", str(root), "--json"])
    assert _is_json(capsys.readouterr().out)


@pytest.mark.parametrize("flags", [["--md", "--json"], ["--json", "--md"],
                                   ["--format", "json", "--md"], ["--md", "--format", "json"],
                                   ["--format", "markdown", "--json"], ["--format", "md", "--json"]])
def test_conflicting_format_flags_are_a_usage_error(flags, repo, capsys):
    code = cli.main(["tree", "--repo", str(repo[0]), *flags])
    out, err = capsys.readouterr()
    assert code == 2 and out == ""
    assert "not allowed with argument" in err or "conflicts with" in err


def test_the_same_format_twice_is_accepted(repo, capsys):
    root = repo[0]
    assert cli.main(["tree", "--repo", str(root), "--format", "json", "--json"]) == 0
    assert _is_json(capsys.readouterr().out)
    assert cli.main(["tests", "--repo", str(root), "--format", "md", "--md"]) == 0
    assert not _is_json(capsys.readouterr().out)


def test_every_report_command_lists_the_shorthands_in_help(capsys):
    for name in cli.ROUTES:
        assert cli.main([name, "--help"]) == 0
        text = capsys.readouterr().out
        if "--format" in text:
            assert "--md" in text and "--json" in text, name
