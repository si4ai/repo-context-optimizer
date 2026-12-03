"""C and C++: extract.py and edges.py (card 1368). The LANGUAGE spec is in rco.registry (see rco.lang).

Files: `.c`, `.h` and the C++ suffixes `.cc`, `.cpp`, `.cxx`, `.c++`,
`.hh`, `.hpp`, `.hxx`, `.h++`, `.inl`, `.ipp`. The Tree shows a header's
declarations (extract.py); a source file shows by path.

Edges: `#include`. A quoted include resolves against the including file's
directory, then the include directories; an angle include only against the
include directories. The include directories are those the build files
name (CMake `include_directories` and `target_include_directories`,
Makefile `-I` flags, meson `include_directories`), then every `include/`
and `src/` directory, shallowest first. An include none of them holds
resolves to the one repo file whose path ends with it, when there is
exactly one (for an angle include, only when it names a directory:
`<fmt/core.h>`, never `<math.h>`); a system header resolves to nothing. A header links to the
source files of the same stem (its implementation: `include/fmt/os.h` to
`src/os.cc`, in its own directory first), and a source file to its
headers of the same stem. The files one CMake command names link to each
other, as they build one target (`add_executable(t a.cc b.cc)`; a
file that is not a test never links to a test that way; a
`${VAR}` set in the same file is expanded, and a command's first word
names `word.cc` when that file exists, for a project's own add-a-test
function). A test file links to the source files beside it that are not
tests (a gtest main, shared helpers), which the test build links in.

Tests: a file named `test_*`, `*_test`, `*-test`, `*_tests`, `*_unittest`,
`*Test` or `*Tests`. A change to a C or C++ file selects every test when
the repo's CI config, top-level Makefile or a test file runs a script test
suite (`runtest`, `tclsh`, `bats`, `pytest`, `prove`): those tests run the
built program, which no include reaches (rco.registry `ci_infra`).
"""
