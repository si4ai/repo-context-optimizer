# COBOL (0.2.1, card 1371)

Method: `rco baseline` counts, for each non-merge commit that changes a code
file, the tokens of the outlined parts of the changed files (rco's side). The
COBOL numbers here add the other side: the same changed COBOL files read
whole at that commit. Only COBOL files count as code, tiktoken `o200k_base`,
at most 200 files per commit, with the language grafted on nothing: this
branch against itself. Before this branch a COBOL file is not code, so
`rco baseline` counted none of these commits (carddemo: 1 commit, a
file in another language; cobol-programming-course: none). A saving is
`(whole - rco) / whole`; a loss is a commit where rco's parts cost more than
the files.

Evidence: `full_vs_parts.py` and the two `*-whole-vs-rco.json` files in
`/workspace/rco021/c-cobol/cobol-evidence/`, run with a fresh facts store.

| repo | head (pinned) | commits | median whole | median rco | saving (median of arms) | per commit, median | better / worse / tie | total |
|---|---|---|---|---|---|---|---|---|
| aws-samples/aws-mainframe-modernization-carddemo | `59cc6c2fd7ebd7ef7925cad552a01a4b8b6e4d5e` | 7 | 12125 | 2854 | 76.5% | 75.5% | 7 / 0 / 0 | 80.4% |
| openmainframeproject/cobol-programming-course | `780b1c9624e066b9d784a738896e493282c5fbf4` | 66 | 1744 | 970 | 44.4% | 35.3% | 56 / 10 / 0 | 27.7% |

carddemo's clone has 32 commits (7 change a COBOL file), too short for a
median alone, so cobol-programming-course (707 commits, 66 of them change a
COBOL file) is the second repo. The 10 losses there are small programs
whose outline costs more than the few lines they replace.

This is not the replay the earlier languages used (`rco replay`, gone in
0.2.0): it has no import hop on the whole side and no "pack skipped" tie.

## Edges

carddemo at the pinned head: 106 COBOL files with 252 edges and 44
`PROGRAM-ID`s. Every `COPY` name that resolved to nothing is a system
copybook (`DFHAID`, `DFHBMSCA`, the MQ `CMQ*` books); `EXEC CICS XCTL
PROGRAM('COADM01C')` and `CALL 'CSUTLDTC'` resolve to their program files.
cobol-programming-course: 32 files, 1 edge, 0 unresolved `COPY` names.
All 138 COBOL files of the two repos extract in 0.5 s, 138 of 138 in fixed
format (no free-format file in either repo; free format is tested on
written text only).

## Test selection

Neither repo has a test suite a build runs, so selection is measured on a
fixture: `tests/fixtures/select/cobol` (3 test programs, 4 programs, 2
copybooks), each test built and run with GnuCOBOL (`cobc`), 10 mutations
(a copybook value, a copybook literal, a program body, a `CALL` target, a
`PROGRAM-ID` rename, the tests themselves). `tools/select_truth.py measure
cobol` ran the failing set; `score cobol`: 12 failing test runs, 13 selected
of 30, 0 misses.

## Limits

- `COPY ... REPLACING` and `EXEC SQL` are not read; a copybook that a
  `REPLACING` renames still links by name.
- A `CALL` by data name (dynamic) adds no edge, and a `PROGRAM-ID` that two
  files share links to both.
- A COBOL test framework that reads the code through a driver file the
  compiler is told about (not a `COPY` or `CALL`) selects nothing; CI or a
  test file naming `cobolcheck`, `zunit`, `runtest`, `bats`, `pytest` or
  `prove` selects every test (the `ci_infra` rule).
- Paragraphs and sections are `procedure` nodes, and the prose call graph skips COBOL (no `PERFORM` graph): its
  bodies are not brace bodies.
- Free format is guessed from the column rules when no `>>SOURCE`
  directive says (more than a tenth of the code lines with a non-indicator
  in column 7).
- The test environment has no lock and no installed set to read: the
  digest is the `cobc --version` output and the `COB_*` variables.
