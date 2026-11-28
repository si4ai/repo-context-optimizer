"""rco affected routes to ci.affected with rco.toml's ignores."""
from rco.ci import affected


def test_affected_is_ci_affected(repo, via_cli, direct):
    root, base, head = repo
    want = affected.AffectedReport(affected.affected(root, base, head, None, ()), False)
    assert via_cli("affected", "--repo", str(root), base, head) == direct(want)
