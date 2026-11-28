"""rco live routes the map at a commit and the captures to ci.live."""
from rco import cli
from rco.ci import live
from rco.core import build
from rco.core.output import Exit


def test_live_is_ci_live(repo, tmp_path, via_cli, direct):
    root, _, head = repo
    schema = tmp_path / "schema.sql"
    schema.write_text("CREATE TABLE t (id int);\n", encoding="utf-8")
    want = live.live(build.build_map(root, head), str(schema), None, [])
    assert via_cli("live", "--repo", str(root), "--schema", str(schema)) == direct(want)


def test_live_with_no_captures_is_a_usage_error(repo):
    root, _, _ = repo
    assert cli.main(["live", "--repo", str(root)]) == Exit.USAGE
