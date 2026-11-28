"""rco diff routes to core.diff."""
from rco.core import diff


def test_diff_is_core_diff(repo, via_cli, direct):
    root, base, head = repo
    assert via_cli("diff", "--repo", str(root), base, head) == direct(diff.diff(root, base, head, None))
