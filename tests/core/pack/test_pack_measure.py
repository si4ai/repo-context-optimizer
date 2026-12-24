"""One map run reads the working tree once, and `used` is still the tokens of the JSON it emits."""
import json
from dataclasses import replace

from rco import cli
from rco.core import fixture, gitread
from rco.core.forest_model import estimate_tokens
from rco.core.pack import _measure, map_json, pack

FILES = {
    "pkg/core.py": "def run():\n    return helper()\n\n\ndef helper():\n    return 1\n",
    "pkg/util.py": "from pkg.core import run\n\n\ndef go():\n    return run()\n",
}


def _reference_used(p):
    used = 0
    for _ in range(4):
        nxt = estimate_tokens(map_json(replace(p, used=used)).decode("utf-8"))
        if nxt == used:
            break
        used = nxt
    return used


def test_used_is_the_fixed_point_of_the_emitted_json(tmp_path):
    repo, sha = fixture.make_repo(tmp_path / "r", FILES)
    for for_paths in (None, ["pkg/core.py"]):
        p = pack(repo, sha, for_paths, fit_to_imports=False)
        assert p.used == _reference_used(replace(p, used=0)) == _measure(replace(p, used=0)).used
        assert json.loads(map_json(p))["used"] == p.used


def test_a_map_of_a_dirty_tree_reads_the_working_tree_once(tmp_path, monkeypatch, capsys):
    repo, sha = fixture.make_repo(tmp_path / "r", FILES)
    (repo / "pkg" / "core.py").write_text(FILES["pkg/core.py"] + "\n\ndef extra():\n    return 2\n")
    reads, snaps = [], []
    real_git, real_snap = gitread._git, gitread.snapshot

    def counted(repo, *args, **kw):
        if args[0] == "ls-files":  # one working-tree read is one `ls-files --others`
            reads.append(1)
        return real_git(repo, *args, **kw)
    monkeypatch.setattr(gitread, "_git", counted)
    monkeypatch.setattr(gitread, "snapshot", lambda *a: (snaps.append(1), real_snap(*a))[1])
    assert cli.main(["map", "--format", "json", "--for", "pkg/core.py", "--repo", str(repo)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(reads) == 1 and len(snaps) == 1
    assert ["pkg.core", "extra"] in out["parts"][0]["changed"]
