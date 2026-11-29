"""rco pack routes to core.pack and leaves its token fields for the events line."""
from rco.commands import common
from rco.core import pack


def test_pack_is_core_pack(repo, via_cli, direct):
    root, _, head = repo
    got = via_cli("pack", "--repo", str(root), "--for", "pkg/b.py")
    p = pack.pack(root, head, ["pkg/b.py"], pack.DEFAULT_BUDGET, None)
    assert got == direct(pack.PackReport(p, "pkg/b.py"))


def test_pack_event_fields(repo):
    root, _, head = repo
    p = pack.pack(root, head, None, 200, None)
    got = pack.event_fields(p)
    assert got["pack_budget"] == 200 and got["pack_overrun"] == max(0, p.used - 200)
    assert set(got) == {"pack_tokens", "pack_budget", "pack_skipped", "pack_overrun"}
    common.take_event()
