"""rco pin routes the --for files to ci.pin."""
from rco.ci import pin


def test_pin_is_make_pin(repo, via_cli, direct):
    root, _, head = repo
    assert via_cli("pin", "--repo", str(root), "--for", "pkg/a.py") == direct(pin.make_pin(root, head, ["pkg/a.py"]))
