"""C test selection on tests/fixtures/c_select: zero misses against the full suite (card 1368).

TRUTH is what a build showed: each mutation was applied to the fixture, both tests
were compiled with gcc (each links src/ and tests/util.c, as CMakeLists.txt builds
them) and run; a test that failed to build or failed its asserts must be selected.

The fixture keeps its tests in checks/ under names that are not test names
(checks/ops.c), and the repo built here puts them at tests/test_ops.c, so this
repo's own selection never sees a C test file.
"""
from pathlib import Path

from rco.ci.affected import affected
from rco.core import fixture

HERE = Path(__file__).resolve().parents[2] / "fixtures" / "c_select"
MOVED = {"checks/ops.c": "tests/test_ops.c", "checks/render.c": "tests/test_render.c"}
# file -> (text replaced, replacement, tests that failed with that change)
TRUTH = {"src/ops.c": ("a + b", "a + b + 1", ("tests/test_ops.c",)),
         "include/calc/ops.h": ("#define CALC_ZERO 0", "#define CALC_ZERO 1", ("tests/test_ops.c",)),
         "src/render.c": ('"%d"', '"%d!"', ("tests/test_render.c",)),
         "src/brackets.h": ('"<"', '"["', ("tests/test_render.c",)),
         "include/calc/render.h": ("void render(char *buf, int x);", "void render(char *buf, long x);",
                                   ("tests/test_ops.c", "tests/test_render.c")),
         "tests/util.c": ("x * 2", "x * 3", ("tests/test_ops.c",)),
         "tests/util.h": ("int twice(int x);", "long twice(int x);", ("tests/test_ops.c", "tests/test_render.c"))}


def _files() -> dict[str, bytes]:
    out = {}
    for p in sorted(HERE.rglob("*")):
        if p.is_file():
            rel = p.relative_to(HERE).as_posix()
            out[MOVED.get(rel, rel.replace("checks/", "tests/"))] = p.read_bytes()
    return out


def test_c_selection_has_zero_misses(tmp_path):
    files = _files()
    repo, base = fixture.make_repo(tmp_path / "c_select", files)
    misses = []
    for path, (old, new, failed) in TRUTH.items():
        text = files[path].decode()
        assert old in text, path
        head = fixture.commit(repo, {path: text.replace(old, new)}, message=path)
        got = affected(repo, base, head)
        assert not got.run_all, (path, got.reasons)
        misses += [(path, f) for f in sorted(set(failed) - set(got.tests))]
        fixture.git(repo, "reset", "-q", "--hard", base)
    assert misses == []


def test_c_selection_narrows(tmp_path):
    files = _files()
    repo, base = fixture.make_repo(tmp_path / "c_select", files)
    head = fixture.commit(repo, {"tests/test_render.c": files["tests/test_render.c"].decode().replace("32", "64")})
    got = affected(repo, base, head)
    assert not got.run_all and got.tests == ("tests/test_render.c",)


def test_a_script_test_suite_selects_every_test(tmp_path):
    files = _files()
    files["Makefile"] = b"test:\n\t./runtest --verbose\n"
    repo, base = fixture.make_repo(tmp_path / "c_select", files)
    head = fixture.commit(repo, {"src/ops.c": files["src/ops.c"].decode().replace("a + b", "b + a")})
    got = affected(repo, base, head)
    assert got.run_all and any("runtest" in r for r in got.reasons)
