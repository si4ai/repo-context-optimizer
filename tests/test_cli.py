"""--help text and stderr progress labels for 0.1.3 wording fixes."""
import re

from rco import cli
from rco.core import fixture
from rco.core.output import Exit


def test_help_names_positionals_and_requires_branches(capsys):
    assert cli.main(["map", "--help"]) == 0
    pack = capsys.readouterr().out
    assert "commit (default: HEAD)" in pack
    assert "paths whose imported files get outlined" in pack

    assert cli.main(["tree", "--help"]) == 0
    assert "commit (default: HEAD)" in capsys.readouterr().out

    assert cli.main(["forest", "--help"]) == 0
    assert "commit (default: HEAD)" in capsys.readouterr().out

    assert cli.main(["diff", "--help"]) == 0
    diff = capsys.readouterr().out
    assert "base commit" in diff and "head commit" in diff

    assert cli.main(["merge-check", "--help"]) == 0
    mc = capsys.readouterr().out
    assert "usage: rco merge-check" in mc
    usage = mc.split("options:")[0]
    # nargs=+ shows BRANCH [BRANCH ...] (first required), not [BRANCH ...] alone
    assert "BRANCH [BRANCH ...]" in usage or "BRANCH BRANCH" in usage
    assert "--order" in mc and "--onto" in mc and "--base" in mc and "--head" in mc


def test_merge_check_progress_uses_the_command_name(tmp_path, capsys):
    repo, _base = fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "",
        "pkg/a.py": "def run() -> int:\n    return 1\n",
        "pkg/b.py": "from pkg.a import run\n\n\ndef main() -> int:\n    return run()\n",
    })
    fixture.git(repo, "switch", "-q", "-c", "other")
    fixture.commit(repo, {"pkg/b.py": "from pkg.a import run\n\n\ndef main() -> int:\n    return run() + 1\n"})
    fixture.git(repo, "switch", "-q", "main")
    fixture.commit(repo, {"pkg/a.py": "def run(x: int = 0) -> int:\n    return x\n"})

    assert cli.main(["merge-check", "--order", "main", "other", "--repo", str(repo)]) in (0, 1)
    err = capsys.readouterr().err
    assert "rco merge-check:" in err
    assert "rco diff:" not in err
    assert "rco plan:" not in err

    assert cli.main(["merge-check", "other", "--onto", "main", "--repo", str(repo)]) in (0, 1)
    err = capsys.readouterr().err
    assert "rco merge-check:" in err
    assert "rco diff:" not in err
    assert "rco triage:" not in err


def test_old_command_names_are_usage_errors(capsys):
    for cmd in ("triage", "notice", "plan"):
        assert cli.main([cmd, "main"]) == Exit.USAGE
        err = capsys.readouterr().err
        assert "invalid choice" in err and cmd in err
        assert cli.main([cmd, "--help"]) == Exit.USAGE
        capsys.readouterr()


def test_update_is_a_usage_error_naming_map_preload(tmp_path, capsys):
    # card 1403: the update command folded into `rco map --preload`; no alias.
    for argv in (["update"], ["update", "HEAD", "--name", "main"], ["update", "--help"]):
        assert cli.main([*argv, "--repo", str(tmp_path)]) == Exit.USAGE, argv
        err = capsys.readouterr().err
        assert "rco map --preload" in err and "rco update" in err, (argv, err)
    assert not (tmp_path / ".rco").exists()


def test_live_is_a_usage_error_naming_verify(tmp_path, capsys):
    # card 1402: live is renamed verify; no alias.
    for argv in (["live"], ["live", "--schema", "x.sql"], ["live", "--help"]):
        assert cli.main([*argv, "--repo", str(tmp_path)]) == Exit.USAGE, argv
        err = capsys.readouterr().err
        assert "rco verify" in err and "rco live" in err, (argv, err)


def test_verify_help_lists_exactly_its_flags(capsys):
    assert cli.main(["verify", "--help"]) == Exit.OK
    flags = set(re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", capsys.readouterr().out))
    assert flags == {"--help", "--schema", "--openapi", "--help-text", "--repo", "--format", "--md", "--json",
                      "--out"}


def test_affected_is_a_usage_error_naming_tests(tmp_path, capsys):
    # card 1400: affected is renamed tests; no alias.
    for argv in (["affected"], ["affected", "--list"], ["affected", "--help"]):
        assert cli.main([*argv, "--repo", str(tmp_path)]) == Exit.USAGE, argv
        err = capsys.readouterr().err
        assert "rco tests" in err and "rco affected" in err, (argv, err)


def test_tests_help_lists_exactly_its_flags(capsys):
    assert cli.main(["tests", "--help"]) == Exit.OK
    flags = set(re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", capsys.readouterr().out))
    assert flags == {"--help", "--staged", "--worktree", "--ignore", "--list", "--passed", "--cautious",
                     "--record", "--full", "--os", "--explain", "--page", "--limit", "--all", "--filter",
                     "--repo", "--format", "--md", "--json", "--out"}


def test_missing_branches_name_the_command(capsys):
    # argparse required-arg errors should name the subcommand.
    assert cli.main(["merge-check"]) == Exit.USAGE
    err = capsys.readouterr().err
    assert err.startswith("rco merge-check:"), err
    assert "the following arguments are required: BRANCH" in err


def test_pack_summary_matches_the_for_pack(capsys):
    # card 1344 (validator 7172 W2): the pack line in `rco --help` describes
    # the 1340-1342 pack, not "Forest plus Trees"
    assert cli.main(["--help"]) == 0
    text = " ".join(capsys.readouterr().out.split())
    assert "Forest plus Trees" not in text
    assert "with --for, Markdown by default: the owning " "modules and the imported modules" in text
