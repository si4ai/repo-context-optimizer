"""Card 1340: `pack --for` outlines the files the --for files import, ranked, not the owning module."""
from rco.core import fixture
from rco.core.pack import pack, pack_markdown


def _fns(prefix: str, n: int) -> str:
    return "\n".join(f"def {prefix}{i}(x: int) -> int:\n    return x + {i}\n" for i in range(n))


def _repo(tmp_path):
    files = {
        "pkg/__init__.py": "",
        "pkg/a/__init__.py": "",
        "pkg/a/f.py": ("from other.x import x0\nfrom far.deep.er.y import y0\n\n\n"
                       "def f_main() -> int:\n    return x0(1) + y0(2)\n"),
        "pkg/a/g.py": _fns("g", 6),  # same module as F, not imported by F
        "other/__init__.py": "",
        "other/x.py": _fns("x", 6),
        "far/__init__.py": "",
        "far/deep/__init__.py": "",
        "far/deep/er/__init__.py": "",
        "far/deep/er/y.py": _fns("y", 6),
    }
    return fixture.make_repo(tmp_path / "scope", files)


def _paths(p):
    return {n.path for t in p.trees for n in t.nodes}


def test_for_outlines_imported_files_only(tmp_path):
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha, ["pkg/a/f.py"], fit_to_imports=False)
    assert _paths(p) == {"other/x.py", "far/deep/er/y.py"}
    names = {c.name for t in p.trees for n in t.nodes for c in n.children}
    # only the imported symbols F names (x0, y0), not every node of the files
    assert {"x0", "y0"} <= names and not {"x5", "y5"} & names
    assert "pkg/a/g.py" not in _paths(p)  # no other file of F's module
    assert "pkg/a/f.py" not in _paths(p)  # no Tree for F itself
    text = pack_markdown(p, "pkg/a/f.py").split("\n## Own files")[0]  # card 1390: the --for file is under Own files
    assert "def g0" not in text and "def f_main" not in text
    (part,) = p.parts  # card 1390: F's own nodes, outline only (no base)
    assert part.path == "pkg/a/f.py" and part.changed is None
    assert "f_main" in {c.name for n in part.nodes for c in n.children}


def test_whole_repo_map_holds_every_tree_without_for(tmp_path):
    from rco.core import build
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha)
    assert p.trees == build.build_map(repo, sha).trees


def _sibling_repo(tmp_path):
    """A script-style folder and an in-package sibling, both imported by name not dotted path."""
    files = {
        "tools/run.py": (
            "import helper\n\n"
            "def main() -> int:\n"
            "    return helper.f(1)\n"
        ),
        "tools/helper.py": (
            "def f(x: int) -> int:\n"
            "    return x + 1\n"
        ),
        "pkg/__init__.py": "",
        "pkg/mod.py": (
            "import sibling\n\n"
            "def use() -> int:\n"
            "    return sibling.g(1)\n"
        ),
        "pkg/sibling.py": (
            "def g(x: int) -> int:\n"
            "    return x * 2\n"
        ),
        "pkg/rel.py": (
            "from .sibling import g\n\n"
            "def use() -> int:\n"
            "    return g(1)\n"
        ),
    }
    return fixture.make_repo(tmp_path / "siblings", files)


def test_for_follows_same_folder_script_import(tmp_path):
    repo, sha = _sibling_repo(tmp_path)
    p = pack(repo, sha, ["tools/run.py"], fit_to_imports=False)
    assert "tools/helper.py" in _paths(p)
    assert "tools/run.py" not in _paths(p)
    text = pack_markdown(p, "tools/run.py").split("\n## Own files")[0]  # card 1390: the --for file is under Own files
    assert "def f" in text and "def main" not in text


def test_for_follows_same_folder_import_inside_a_package(tmp_path):
    repo, sha = _sibling_repo(tmp_path)
    p = pack(repo, sha, ["pkg/mod.py"], fit_to_imports=False)
    assert "pkg/sibling.py" in _paths(p)
    assert "pkg/mod.py" not in _paths(p)
    text = pack_markdown(p, "pkg/mod.py").split("\n## Own files")[0]  # card 1390: the --for file is under Own files
    assert "def g" in text and "def use" not in text


def test_for_follows_same_folder_relative_import(tmp_path):
    repo, sha = _sibling_repo(tmp_path)
    p = pack(repo, sha, ["pkg/rel.py"], fit_to_imports=False)
    assert "pkg/sibling.py" in _paths(p)
    assert "pkg/rel.py" not in _paths(p)
    text = pack_markdown(p, "pkg/rel.py").split("\n## Own files")[0]  # card 1390: the --for file is under Own files
    assert "def g" in text and "def use" not in text
    p2 = pack(repo, sha, ["pkg/rel.py"], fit_to_imports=False)
    assert pack_markdown(p2, "pkg/rel.py").split("\n## Own files")[0] == text


def test_same_folder_import_packs_are_byte_identical(tmp_path):
    repo, sha = _sibling_repo(tmp_path)
    a = pack_markdown(pack(repo, sha, ["tools/run.py"], fit_to_imports=False), "tools/run.py")
    b = pack_markdown(pack(repo, sha, ["tools/run.py"], fit_to_imports=False), "tools/run.py")
    assert a == b and "def f" in a
