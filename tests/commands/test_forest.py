"""rco forest routes to core.forest, and an empty repo gives an empty Forest."""
from rco.core import fixture, forest
from rco.core.forest_model import Forest


def test_forest_is_build_forest(repo, via_cli, direct):
    root, _, head = repo
    assert via_cli("forest", "--repo", str(root)) == direct(forest.ForestReport(forest.build_forest(root, head)))


def test_forest_of_a_repo_with_no_commit(tmp_path, via_cli, direct):
    empty = tmp_path / "empty"
    empty.mkdir()
    fixture.git(empty, "init", "-q")
    assert via_cli("forest", "--repo", str(empty)) == direct(forest.ForestReport(Forest("HEAD", ())))
