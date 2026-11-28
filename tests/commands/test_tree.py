"""rco tree routes to build_map and MapReport."""
from rco.core import build
from rco.core.render import MapReport


def test_tree_is_build_map(repo, via_cli, direct):
    root, _, head = repo
    assert via_cli("tree", "--repo", str(root)) == direct(MapReport(build.build_map(root, head)))


def test_tree_for_limits_the_modules(repo, via_cli, direct):
    root, _, head = repo
    got = via_cli("tree", "--repo", str(root), "--for", "pkg/a.py")
    assert got == direct(MapReport(build.build_map(root, head, ["pkg/a.py"])))
