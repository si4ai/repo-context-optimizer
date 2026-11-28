"""rco notice routes to ci.triage.notice."""
from rco.ci import triage
from rco.core import fixture


def test_notice_is_triage_notice(repo, via_cli, direct):
    root, base, _ = repo
    fixture.git(root, "branch", "other", base)
    got = via_cli("notice", "other", "--base", base, "--head", "main", "--repo", str(root))
    assert got == direct(triage.notice(root, base, "main", ["other"]))
