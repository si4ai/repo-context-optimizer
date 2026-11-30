"""card 1360: the pack carries call sites of a changed public name in importers."""
from rco.core import fixture
from rco.core.forest_model import pack_from_obj, pack_to_obj
from rco.core.pack import pack, pack_markdown
from rco.measure.meter import call_site_in_pack

V1 = "def add(a: int, b: int) -> int:\n    return a + b\n"
V2 = "def add(a: int, b: int, c: int = 0) -> int:\n    return a + b + c\n"
BODY = "def add(a: int, b: int) -> int:\n    return b + a\n"


def _use(n: int) -> str:
    """An importer of pkg/lib.py."""
    fns = "\n".join(f"def helper{i}(x: int) -> int:\n    return x * {i} + {i}\n" for i in range(n))
    return f"from pkg.lib import add\n\n\n{fns}\n\ndef run() -> int:\n    return add(1, 2)\n"


def _repo(tmp_path, use_size=60):
    repo, _ = fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "",
        "pkg/lib.py": V1,
        "app/__init__.py": "",
        "app/use.py": _use(use_size),
    })
    return repo


def _head_and_parent(repo):
    return (fixture.git(repo, "rev-parse", "HEAD").strip(),
            fixture.git(repo, "rev-parse", "HEAD^").strip())


def test_signature_change_puts_the_call_site_in_the_pack(tmp_path):
    repo = _repo(tmp_path)
    fixture.commit(repo, {"pkg/lib.py": V2})
    head, parent = _head_and_parent(repo)
    p = pack(repo, head, ["pkg/lib.py"], as_if_head=True, base=parent)
    assert [(c.path, c.line, c.name) for c in p.calls] == [("app/use.py", 1, "add")]
    text = pack_markdown(p, "pkg/lib.py")
    assert "## Call sites" in text
    assert "- app/use.py:1: from pkg.lib import add" in text
    assert call_site_in_pack(pack_to_obj(p), "app/use.py", "add")
    assert pack_from_obj(pack_to_obj(p)) == p


def test_no_base_or_body_only_change_adds_nothing(tmp_path):
    repo = _repo(tmp_path)
    fixture.commit(repo, {"pkg/lib.py": BODY})
    head, parent = _head_and_parent(repo)
    for p in (pack(repo, head, ["pkg/lib.py"], as_if_head=True),
              pack(repo, head, ["pkg/lib.py"], as_if_head=True, base=parent)):
        assert p.calls == ()
        assert "## Call sites" not in pack_markdown(p, "pkg/lib.py")
        assert "nothing to add" in pack_markdown(p, "pkg/lib.py")  # lib.py imports nothing


def test_working_tree_signature_edit_compares_with_head(tmp_path):
    repo = _repo(tmp_path)
    head = fixture.git(repo, "rev-parse", "HEAD").strip()
    fixture.write_files(repo, {"pkg/lib.py": V2})
    p = pack(repo, head, ["pkg/lib.py"])
    assert [(c.path, c.name) for c in p.calls] == [("app/use.py", "add")]
    assert p.built is not None and p.built.source == "worktree"


def test_small_importer_still_gets_its_call_site(tmp_path):
    # card 1388: no 128-token minimum, so a small importer's call site is kept
    repo = _repo(tmp_path, use_size=0)
    fixture.commit(repo, {"pkg/lib.py": V2})
    head, parent = _head_and_parent(repo)
    p = pack(repo, head, ["pkg/lib.py"], as_if_head=True, base=parent)
    assert [(c.path, c.name) for c in p.calls] == [("app/use.py", "add")]
    assert "nothing to add" not in pack_markdown(p, "pkg/lib.py")
