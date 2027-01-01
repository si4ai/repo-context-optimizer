"""rco.commands.common: the repo, a commit that may not exist yet, the --for warning, the event."""
import argparse

from rco.commands import common
from rco.core import fixture


def test_resolve_sha_is_none_only_for_head_of_an_empty_repo(tmp_path, repo):
    root, base, head = repo
    empty = tmp_path / "empty"
    empty.mkdir()
    fixture.git(empty, "init", "-q")
    assert common.resolve_sha(empty, "HEAD") is None
    assert common.resolve_sha(root, "HEAD") == head
    assert common.resolve_sha(root, base) == base


def test_warn_unmatched_for_names_only_the_missed_paths(repo, capsys):
    root, _, head = repo
    common.warn_unmatched_for(root, head, ["pkg/a.py", "nope/x.py"])
    err = capsys.readouterr().err
    assert "nope/x.py" in err and "pkg/a.py" not in err
    common.warn_unmatched_for(root, head, ["pkg/a.py"])
    assert capsys.readouterr().err == ""


def test_an_event_is_taken_once():
    common.set_event({"map_tokens": 1})
    assert common.take_event() == {"map_tokens": 1}
    assert common.take_event() is None


def test_repo_of_reads_the_repo_flag(tmp_path):
    assert common.repo_of(argparse.Namespace(repo=str(tmp_path))) == tmp_path


import threading

from rco.commands.common import Command, ReportCommand


def test_events_on_two_threads_do_not_clobber_each_other():
    seen = {}

    def worker(name, value):
        common.set_event({name: value})
        seen[name] = common.take_event()
        seen[name + "_after"] = common.take_event()

    t1 = threading.Thread(target=worker, args=("a", 1))
    t2 = threading.Thread(target=worker, args=("b", 2))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert seen == {"a": {"a": 1}, "a_after": None, "b": {"b": 2}, "b_after": None}


def test_command_adds_shared_flags_after_subclass_flags_and_help_names_them():
    class X(Command):
        name = "x"
        help = "demo"

        def add_arguments(self, p):
            p.add_argument("--for", dest="for_paths")

    names = [a.dest for a in X().parser()._actions]
    assert names.index("for_paths") < names.index("repo")
    assert "format" in names and "out" in names


def test_report_command_skips_shared_flags_when_told():
    class Y(ReportCommand):
        name = "y"
        help = "demo"
        shared = False

        def add_arguments(self, p):
            p.add_argument("file")

        def report(self, args):
            return args.file

    dests = {a.dest for a in Y().parser()._actions}
    assert "file" in dests and "repo" not in dests and "format" not in dests


def test_default_format_follows_the_primary_reader():
    """Agent-read commands default to Markdown; slicing and script commands default to JSON.
    Markdown stays an option everywhere, and so does JSON."""
    from rco.cli import ROUTES
    agent_read = {"tree", "forest", "diff", "merge-check", "suspects", "init", "touch", "tests", "conform"}
    without = []
    for name, spec in ROUTES.items():
        fmt = [a for a in spec.parser()._actions if "--format" in a.option_strings]
        if not fmt:
            without.append(name)
            continue
        expected = "markdown" if name in agent_read else "json"
        assert fmt[0].default == expected, name
        assert set(fmt[0].choices) == {"json", "markdown", "md"}, name  # md is markdown
        shorts = {o for a in spec.parser()._actions for o in a.option_strings}
        assert {"--md", "--json"} <= shorts, name
    assert without == []


def test_markdown_renders_the_same_object(repo, capsys):
    """--format markdown is the same report rendered, not JSON converted (card 1394)."""
    import json

    from rco import cli
    from rco.core.output import Exit
    root, base, head = repo
    for argv in (["tree"], ["forest"], ["diff", base, head], ["tests", base, head]):
        code = cli.main([*argv, "--repo", str(root), "--json"])
        obj = json.loads(capsys.readouterr().out)
        assert code in (Exit.OK, Exit.FINDINGS) and isinstance(obj, dict), argv
        assert cli.main([*argv, "--repo", str(root), "--format", "markdown"]) == code
        md = capsys.readouterr().out
        assert md.startswith("# rco ") and not md.startswith("{"), argv
