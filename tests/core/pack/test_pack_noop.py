"""Card 1341: a one-note map when nothing in-repo is imported; card 1388: no budget.

with --for, an imported file is outlined at the symbols the --for files name."""
import json

from rco import cli
from rco.core import fixture
from rco.core.forest_model import estimate_tokens
from rco.core.output import Exit
from rco.core.pack import pack, pack_markdown


def walk_nodes(n):
    yield n
    for c in n.children:
        yield from walk_nodes(c)


def _fns(prefix: str, n: int) -> str:
    return "\n".join(f"def {prefix}{i}(x: int) -> int:\n    return x + {i}\n" for i in range(n))


def _repo(tmp_path, n=400):
    files = {
        "app/__init__.py": "",
        "app/solo.py": "import json\n\n\ndef solo() -> str:\n    return json.dumps(1)\n",
        "app/user.py": "from lib.big import f0\n\n\ndef use() -> int:\n    return f0(1)\n",
        "lib/__init__.py": "",
        "lib/big.py": _fns("f", n),
        "other/__init__.py": "",
        "other/z.py": _fns("z", 50),
    }
    return fixture.make_repo(tmp_path / "scaled", files)


def test_no_in_repo_imports_prints_short_noop_pack(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha, ["app/solo.py"])
    text = pack_markdown(p, "app/solo.py")
    assert p.forest == () and p.trees == ()
    assert "nothing to add for these files" in text
    assert "## Forest" not in text
    head = text.split("\n## Own files")[0]
    assert head.strip().count("\n") == 0 and estimate_tokens(head) < 40  # one short line
    # card 1390: the --for file is not omitted: its parts follow the note
    (part,) = p.parts
    assert part.path == "app/solo.py" and part.nodes and "## Own files" in text
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "app/solo.py"]) == Exit.OK
    assert "nothing to add for these files" in capsys.readouterr().out


def test_noop_pack_has_no_stale_warning_when_worktree_is_included(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    (repo / "app" / "solo.py").write_text("x = 1\n")
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "app/solo.py"]) == Exit.OK
    lines = json.loads(capsys.readouterr().out)["notes"]
    assert any("nothing to add for these files" in x for x in lines)
    assert all("changed since this map" not in x for x in lines)


def _sized(tokens: int) -> str:
    """Python source whose estimated tokens are exactly `tokens`."""
    head = "def g(x: int) -> int:\n    return x\n"
    pad = ""
    text = head + "# " + pad + "\n"
    while estimate_tokens(text) < tokens:
        pad += "z9 "
        text = head + "# " + pad + "\n"
        if len(pad) > tokens * 16:
            break
    # if the last chunk jumped past `tokens`, trim one character at a time
    while estimate_tokens(text) > tokens and pad:
        pad = pad[:-1]
        text = head + "# " + pad + "\n"
    assert estimate_tokens(text) == tokens, (estimate_tokens(text), tokens)
    return text


def _small_repo(tmp_path, imported_tokens: int):
    files = {
        "app/__init__.py": "",
        "app/tiny.py": "from lib.small import g\n\n\ndef use() -> int:\n    return g(1)\n",
        "lib/__init__.py": "",
        "lib/small.py": _sized(imported_tokens),
    }
    return fixture.make_repo(tmp_path / f"small{imported_tokens}", files)


def test_a_small_import_is_still_mapped(tmp_path, capsys):
    # card 1388: no 128-token minimum; a small imported file is outlined, not skipped
    repo, sha = _small_repo(tmp_path, 40)
    p = pack(repo, sha, ["app/tiny.py"])
    assert not [n for n in p.notes if "nothing to add" in n or "budget" in n]
    assert any(n.path == "lib/small.py" for t in p.trees for n in t.nodes)
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "app/tiny.py"]) == Exit.OK
    assert '"name":"g"' in capsys.readouterr().out


def test_large_import_is_not_cut(tmp_path):
    # card 1388: no cap at half the imported tokens. the imported file keeps
    # the symbol the --for file names (f0) and drops the ones it does not
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha, ["app/user.py"])
    names = {n.name for t in p.trees for top in t.nodes if top.path == "lib/big.py"
             for n in walk_nodes(top)}
    assert "f0" in names and not {f"f{i}" for i in range(1, 400)} & names
    assert not [n for n in p.notes if "budget" in n]


def test_imports_are_nearest_first(tmp_path):
    """Several imports: all kept, nearest first (rank stays, cuts are gone)."""
    files = {
        "app/__init__.py": "",
        "app/user.py": (
            "from near.a import n0\nfrom mid.b import m0\nfrom far.deep.c import f0\n\n"
            "def use() -> int:\n    return n0() + m0() + f0()\n"
        ),
        "near/__init__.py": "",
        "near/a.py": _fns("n", 8),
        "mid/__init__.py": "",
        "mid/b.py": _fns("m", 8),
        "far/__init__.py": "",
        "far/deep/__init__.py": "",
        "far/deep/c.py": _fns("f", 8),
    }
    repo, sha = fixture.make_repo(tmp_path / "rank", files)
    p = pack(repo, sha, ["app/user.py"], fit_to_imports=False)
    order = list(dict.fromkeys(n.path for t in p.trees for n in t.nodes))
    # nearer directory first, then by path
    assert order == ["mid/b.py", "near/a.py", "far/deep/c.py"]
