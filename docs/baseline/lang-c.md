# C and C++ test selection (card 1368)

Method: `rco tests PARENT COMMIT` for each of the newest 120 non-merge commits
of fmtlib/fmt, once with release/0.2.1 at `c082ebd` (before) and once with
this branch (after). A commit's truth is the set of fmt test programs whose
binary holds a file the commit changed, built at the pinned head with GCC
14.2: each test is what fmt's `test/CMakeLists.txt` builds (`add_fmt_test`:
its own sources, then the static libraries `test-main`, `fmt` and `gtest`,
pulling an archive member only when it defines a symbol still undefined, as
GNU ld does; weak definitions count too, so the truth can only be larger),
and a file is in a test when it is the source of an object in the binary or
a header in that object's `-MMD` list. A miss is a truth test that the run
neither selected nor covered with "run all". The truth is read at the head
and applied to older commits, so a file that moved since is not in it.

Harness and raw rows: `measure_sel.py` and `truth-fmt/` in the card's
evidence folder (`truth.py` builds the truth from the objects).

## fmtlib/fmt

| item | value |
|---|---|
| repo | fmtlib/fmt, head pinned at `50ba042c25e6ba793bf3f4b1d64b644a2f97c87b`, 600-commit shallow clone; 26 test files rco counts at the head (`*-test.cc`, `c-test.c`), 21 test programs in the truth |
| commits | the newest 120 non-merge commits; 100 change a file some test binary holds |
| misses after | 0 |
| misses before | 516 test runs on 28 commits: each changed only headers or sources, a Python helper under `support/` names the header, so the run selected no test (`select: none`) |
| answers before | 86 run all, 34 none |
| answers after | 98 a test list (43 of them narrower than all 26 test files), 14 run all (a CMake or CI change), 8 none (docs) |
| test files run, all 120 commits | before 2,236 (with the 516 missed runs not run); after 2,050; the truth needs 1,419 |

Where after selects more than the truth: a header's same-stem source and the
files one CMake command builds link both ways inside a library
(`add_library(fmt src/format.cc src/os.cc)`), so a change to `os.h` reaches
every test that links `format.cc`, while the linker pulls `os.o` only into
the tests that call it.

## redis/redis

redis runs its tests with `./runtest` (Tcl) on the built server, which no
include reaches, so a C change there selects every test (the `ci_infra`
rule). On the newest 60 non-merge commits at `ff28c55fcc15a84016b2e5571713406d09b8fc01`:
before 55 run all and 5 none, after 55 run all and 5 none (the same answers).

## Token savings

Not measured. The per-commit replay the earlier language replays used
(`rco replay`, gone since 0.1.9's `rco baseline`) needs a graft onto
`8730f35`, as the Docker replay did; that run is open on the card.

## Limits

- One C++ repo with C++ tests. A repo whose tests are another language's
  scripts that the CI does not name (`runtest`, `tclsh`, `bats`, `pytest`,
  `prove`) gets a narrowed answer that may skip them.
- A test target that a project's own CMake function assembles from more
  than its first word plus a source suffix and the files it names is not
  read (fmt's `HEADER_ONLY` adds `src/os.cc`; the rule that a test links
  its directory's non-test sources reaches it here).
- Makefile targets and meson `executable()` sources are not read as
  targets; their `-I` flags and `include_directories` are.
