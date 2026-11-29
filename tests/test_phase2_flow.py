"""Phase 2 fold: update, prose and pack work together on one SQLite store."""
import json

from rco import cli
from rco.core import fixture
from rco.core.output import Exit
from rco.prose import drain_queue
from rco.store.sqlite import open_repo_store

FILES = {
    "pkg/__init__.py": '"""Pkg does the work."""\n',
    "pkg/core.py": "from util import helpers\n\n\ndef run(x: int) -> int:\n    return helpers.clamp(x)\n",
    "util/__init__.py": '"""Small helpers."""\n',
    "util/helpers.py": "def clamp(x: int) -> int:\n    return max(0, x)\n",
}


def _pack(repo, capsys, *args):
    code = cli.main(["pack", "--repo", str(repo), "--format", "json", *args])
    return code, json.loads(capsys.readouterr().out)


def test_update_drain_pack(tmp_path, capsys):
    repo, a = fixture.make_repo(tmp_path / "r", FILES)
    assert cli.main(["update", "--repo", str(repo)]) == Exit.OK
    capsys.readouterr()
    store = open_repo_store(repo)
    assert drain_queue(repo, store) == 0  # CLI already mined the queued rows
    code, p = _pack(repo, capsys, "--for", "pkg/core.py")
    # util/helpers.py is small, but pack still outlines it at the minimum budget
    assert code == Exit.OK and p["stale"] == []
    assert [n for n in p["notes"] if n.startswith("nothing to add")] == []
    named = ({e["id"] for e in p["forest"]}
             | {h["id"] for h in p["hop"]}
             | {n["path"] for t in p["trees"] for n in t["nodes"]}
             | {t.split(":", 1)[1] for t in p["trimmed"] if t.startswith(("hop:", "forest:", "node:"))})
    assert "util" in named or any("helpers.py" in x for x in named)
    code, p = _pack(repo, capsys)
    assert code == Exit.OK and p["stale"] == [] and p["notes"] == []
    forest = {e["id"]: e for e in p["forest"]}
    assert forest["pkg"]["prose"]["text"] == "Pkg does the work."
    assert forest["pkg"]["depends_on"] == ["util"]

    # card 1344 (validator 7172 W2): with helpers big enough to outline, the
    # --for pack is read from the store and names util as its one hop
    body = "".join(f"def clamp{i}(x: int) -> int:\n    y = max(0, x) + {i}\n    z = y * 3 - x\n"
                   f"    w = [k for k in range(z % 9) if k % 2]\n    return y + z + sum(w)\n\n"
                   for i in range(12))
    fixture.commit(repo, {"util/helpers.py": "def clamp(x: int) -> int:\n    return max(0, x)\n\n\n" + body})
    assert cli.main(["update", "--repo", str(repo)]) == Exit.OK
    capsys.readouterr()
    code, p = _pack(repo, capsys, "--for", "pkg/core.py")
    assert code == Exit.OK and p["stale"] == []  # a real pack: no "nothing to add" note
    assert [n for n in p["notes"]
            if not n.startswith(("budget scaled to ", "budget set to "))] == []
    paths = {n["path"] for t in p["trees"] for n in t["nodes"]}
    assert "util/helpers.py" in paths
    # card 1347: util is named once, as a Forest line or a hop line (or a cut)
    named = ({e["id"] for e in p["forest"]}
             | {h["id"] for h in p["hop"]}
             | {t.split(":", 1)[1] for t in p["trimmed"] if t.startswith(("hop:", "forest:"))})
    assert "util" in named
    assert not ({e["id"] for e in p["forest"]} & {h["id"] for h in p["hop"]})

    b = fixture.commit(repo, {"util/helpers.py": "def clamp(x: int, lo: int = 0) -> int:\n    return max(lo, x)\n"})
    assert cli.main(["update", "--repo", str(repo)]) == Exit.OK
    capsys.readouterr()
    code, p = _pack(repo, capsys)
    assert code == 0 and p["stale"] == [] and p["sha"] == b  # already mined after update
    assert drain_queue(repo, store) == 0
    assert fixture.git(repo, "status", "--porcelain", "--untracked-files=all") == ""
