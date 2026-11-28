"""rco init refuses flag pairs that cannot go together, then runs rco.init."""
from rco import cli
from rco.core.output import Exit


def test_init_refuses_hooks_with_remove_hooks(repo):
    root, _, _ = repo
    assert cli.main(["init", "--repo", str(root), "--hooks", "--remove-hooks"]) == Exit.USAGE


def test_init_refuses_metrics_without_ci(repo):
    root, _, _ = repo
    assert cli.main(["init", "--repo", str(root), "--no-ci", "--metrics"]) == Exit.USAGE


def test_init_writes_the_config(repo):
    root, _, _ = repo
    assert cli.main(["init", "--repo", str(root), "--no-ci"]) == Exit.OK
    assert (root / "rco.toml").is_file()
