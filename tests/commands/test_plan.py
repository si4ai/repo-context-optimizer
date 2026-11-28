"""rco plan routes the branches to ci.plan."""
from rco.ci import plan
from rco.core import fixture


def test_plan_is_ci_plan(repo, via_cli, direct):
    root, base, _ = repo
    fixture.git(root, "branch", "other", base)
    assert via_cli("plan", "main", "other", "--repo", str(root)) == direct(plan.plan(root, ["main", "other"], None))
