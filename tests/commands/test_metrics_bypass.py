"""rco metrics bypass refuses flags that cannot go together."""
import pytest

from rco import cli
from rco.core.output import Exit, UsageError
from rco.measure import bypass


@pytest.mark.parametrize("base,days,window", [("x", 3, 0), (None, 0, 0), (None, None, -1)])
def test_check_window_refuses(base, days, window):
    with pytest.raises(UsageError):
        bypass.check_window(base, days, window)


def test_bypass_is_measure_bypass(repo, tmp_path, via_cli, direct):
    root, base, _ = repo
    (root / ".rco").mkdir()
    assert cli.main(["pack", "--repo", str(root)]) == Exit.OK  # writes one events line
    ev = root / ".rco" / "events.jsonl"
    found, bad = bypass.read_events(ev)
    want = bypass.bypass(root, found, bypass.code_commits(root, base, 14), 240 * 60, bad, False)
    assert via_cli("metrics", "bypass", "--repo", str(root), "--base", base, "--events", str(ev)) == direct(want)


def test_bypass_usage_error(repo):
    root, _, _ = repo
    assert cli.main(["metrics", "bypass", "--repo", str(root), "--days", "0"]) == Exit.USAGE
