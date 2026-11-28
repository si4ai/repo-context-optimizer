"""rco update publishes a commit to the store and drains the prose queue."""
from rco import cli
from rco.core.output import Exit


def test_update_creates_the_store_and_names_the_pointer(repo, tmp_path):
    root, _, _ = repo
    out = tmp_path / "u.json"
    assert cli.main(["update", "--repo", str(root), "--format", "json", "--out", str(out)]) == Exit.OK
    assert (root / ".rco" / "rco.db").is_file()
    assert b'"main"' in out.read_bytes()
