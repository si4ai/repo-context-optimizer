"""rco triage routes to ci.triage."""
from rco.ci import triage
from rco.core import fixture


def test_triage_is_ci_triage(repo, via_cli, direct):
    root, base, _ = repo
    fixture.git(root, "branch", "other", base)
    assert via_cli("triage", "other", "--onto", "main", "--repo", str(root)) == \
        direct(triage.triage(root, ["other"], "main"))
