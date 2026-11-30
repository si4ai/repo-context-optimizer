"""rco map routes to core.pack, is JSON by default, and leaves its token fields for the events line."""
from rco.commands import common
from rco.core import pack


def test_map_is_core_pack(repo, via_cli, direct):
    root, _, head = repo
    got = via_cli("map", "--repo", str(root), "--for", "pkg/b.py")
    p = pack.pack(root, head, ["pkg/b.py"], None)
    assert got == direct(pack.PackReport(p, "pkg/b.py"))


def test_map_event_fields(repo):
    root, _, head = repo
    p = pack.pack(root, head, None, None)
    got = pack.event_fields(p)
    assert got == {"pack_tokens": p.used, "pack_skipped": False}
    common.take_event()
