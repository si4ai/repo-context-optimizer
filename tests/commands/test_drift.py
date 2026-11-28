"""rco drift routes the pin files to ci.pin.drift."""
from rco.ci import pin
from rco.core import canon


def test_drift_after_a_change_is_pin_drift(repo, tmp_path, via_cli, direct):
    root, base, head = repo
    f = tmp_path / "a.json"
    f.write_bytes(canon.canonical_json(pin.make_pin(root, base, ["pkg/a.py"]).to_obj()))
    assert via_cli("drift", str(f), "--repo", str(root)) == direct(pin.drift(root, [f], head))
