"""rco check routes a claimed map to ci.check."""
from rco.ci import check
from rco.core import build, canon


def test_check_of_its_own_map_is_clean(repo, tmp_path, via_cli, direct):
    root, _, head = repo
    claim = tmp_path / "map.json"
    claim.write_bytes(canon.canonical_json(canon.map_to_obj(build.build_map(root, head))))
    assert via_cli("check", "--repo", str(root), str(claim)) == direct(check.check(root, head, check.read_claim(str(claim))))


def test_check_needs_a_map_or_the_selftest(via_cli, repo):
    root, _, _ = repo
    assert via_cli("check", "--repo", str(root))[0] == 2
