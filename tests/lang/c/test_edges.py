"""C and C++ include edges and the repo facts they read (rco.lang.c.edges), card 1368.

The layout follows fmtlib/fmt at 50ba042c25e6ba793bf3f4b1d64b644a2f97c87b (MIT):
CMakeLists.txt names `include` with target_include_directories, test/CMakeLists.txt
builds each test with add_fmt_test and names test-main's sources in a set().
"""
from pathlib import Path

from rco.core.edges import file_edges, repo_facts

ROOT_CMAKE = b"""\
add_library(fmt src/format.cc src/os.cc)
target_include_directories(fmt ${FMT_SYSTEM_HEADERS_ATTRIBUTE} BEFORE PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:${FMT_INC_DIR}>)
"""
TEST_CMAKE = b"""\
set(TEST_MAIN_SRC test-main.cc gtest-extra.cc gtest-extra.h util.cc)
add_library(test-main STATIC ${TEST_MAIN_SRC})
add_fmt_test(args-test)
add_fmt_test(format-impl-test HEADER_ONLY header-only-test.cc)
"""
FILES = {
    "CMakeLists.txt": ROOT_CMAKE,
    "test/CMakeLists.txt": TEST_CMAKE,
    "include/fmt/base.h": b"#include <stdio.h>\n",
    "include/fmt/format.h": b'#include "base.h"\n',
    "include/fmt/os.h": b'#include "format.h"\n',
    "src/format.cc": b'#include "fmt/format-inl.h"\n',
    "include/fmt/format-inl.h": b'#include "format.h"\n',
    "src/os.cc": b'#include "fmt/os.h"\n',
    "test/args-test.cc": b'#include "fmt/args.h"\n#include "gtest/gtest.h"\n',
    "include/fmt/args.h": b'#include "base.h"\n// #include "os.h"\n',
    "test/gtest/gtest/gtest.h": b"",
    "test/test-main.cc": b'#include "gtest/gtest.h"\n',
    "test/gtest-extra.cc": b'#include "gtest-extra.h"\n',
    "test/gtest-extra.h": b'#include "fmt/os.h"\n',
    "test/util.cc": b'#include "util.h"\n',
    "test/util.h": b'#include <string>\n',
    "test/format-impl-test.cc": b'#include "test-assert.h"\n',
    "test/header-only-test.cc": b'#include "fmt/base.h"\n',
    "test/test-assert.h": b"",
    "test/math.h": b"",
    "deps/lua/src/lua.h": b"",
    "src/script.c": b'#include <math.h>\n#include "lua.h"\nconst char *s = "#include \\"os.h\\"";\n',
}


def _edges(path, files=FILES):
    f = repo_facts(frozenset(files), files)
    return set(file_edges(path, files[path], f))


def test_quoted_include_resolves_beside_the_file_then_in_include_dirs():
    assert _edges("include/fmt/format.h") == {"include/fmt/base.h", "src/format.cc"}
    # include/ from CMake, the same stem, and format.cc from add_library(fmt ...)
    assert _edges("src/os.cc") == {"include/fmt/os.h", "src/format.cc"}


def test_header_links_to_its_same_stem_source_and_back():
    assert _edges("include/fmt/os.h") == {"include/fmt/format.h", "src/os.cc"}
    assert "include/fmt/format.h" in _edges("src/format.cc")


def test_angle_system_header_never_resolves_to_a_same_named_repo_file():
    got = _edges("src/script.c")
    assert "test/math.h" not in got
    assert "deps/lua/src/lua.h" in got  # quoted, found by its unique path ending
    assert "include/fmt/os.h" not in got  # an include inside a string


def test_commented_include_adds_no_edge():
    assert _edges("include/fmt/args.h") == {"include/fmt/base.h"}


def test_files_of_one_cmake_command_link_and_a_library_never_links_to_a_test():
    assert "test/header-only-test.cc" in _edges("test/format-impl-test.cc")  # add_fmt_test(name ...)
    assert "test/format-impl-test.cc" not in _edges("test/test-main.cc")
    assert "src/os.cc" in _edges("src/format.cc")  # add_library(fmt src/format.cc src/os.cc)
    assert {"test/gtest-extra.cc", "test/util.cc"} <= _edges("test/test-main.cc")  # ${TEST_MAIN_SRC}


def test_a_test_links_to_the_non_test_sources_beside_it():
    got = _edges("test/args-test.cc")
    assert {"test/test-main.cc", "test/gtest-extra.cc", "test/util.cc"} <= got
    assert "test/header-only-test.cc" not in got
    assert "test/gtest/gtest/gtest.h" in got  # no include dir holds it: its unique path ending


def _select_fixture() -> dict[str, bytes]:
    import sys
    root = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(root))
    from tools import select_truth
    return select_truth.files("c")


def test_a_changed_test_selects_only_itself(tmp_path):
    from rco.ci.affected import affected
    from rco.core import fixture
    files = _select_fixture()
    repo, base = fixture.make_repo(tmp_path / "c", files)
    head = fixture.commit(repo, {"tests/test_render.c": files["tests/test_render.c"].decode().replace("32", "64")})
    got = affected(repo, base, head)
    assert not got.run_all and got.tests == ("tests/test_render.c",)


def test_a_script_test_suite_selects_every_test(tmp_path):
    from rco.ci.affected import affected
    from rco.core import fixture
    files = {**_select_fixture(), "Makefile": b"test:\n\t./runtest --verbose\n"}
    repo, base = fixture.make_repo(tmp_path / "c", files)
    head = fixture.commit(repo, {"src/ops.c": files["src/ops.c"].decode().replace("a + b", "b + a")})
    got = affected(repo, base, head)
    assert got.run_all and any("runtest" in r for r in got.reasons)
