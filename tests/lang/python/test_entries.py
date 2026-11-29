"""Python entry points: [project.scripts] targets and a package's __main__.py."""
from rco.lang.python.entries import entry_points

OWNER = {"src/pkg/cli.py": "src/pkg", "src/pkg/__init__.py": "src/pkg", "tools/run.py": "tools"}


def _eps(pyproject: bytes | None, paths=tuple(OWNER), owner=OWNER):
    src = {} if pyproject is None else {"pyproject.toml": pyproject}
    return entry_points(list(paths), src, owner)


def test_scripts_map_to_the_module_owning_their_target():
    got = _eps(b'[project.scripts]\ntool = "pkg.cli:main"\nrun = "tools.run"\nnope = "missing:x"\n')
    assert got == {"src/pkg": {"tool"}, "tools": {"run"}}


def test_no_pyproject_broken_toml_or_odd_scripts_give_nothing():
    assert _eps(None) == {}
    assert _eps(b"[project\n") == {}
    assert _eps(b'[project]\nscripts = "x"\n') == {}
    assert _eps(b"\xff\xfe") == {}


def test_a_main_module_is_an_entry_point():
    owner = {**OWNER, "src/pkg/__main__.py": "src/pkg", "__main__.py": "."}
    assert _eps(None, owner, owner) == {"src/pkg": {"__main__"}, ".": {"__main__"}}
