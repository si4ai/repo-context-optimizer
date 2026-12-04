"""COBOL COPY, CALL and EXEC CICS LINK/XCTL edges (rco.lang.cobol.edges), card 1371.

The layout and names follow aws-samples/aws-mainframe-modernization-carddemo at
59cc6c2fd7ebd7ef7925cad552a01a4b8b6e4d5e (Apache-2.0): app/cbl, app/cpy and app/cpy-bms, whose
copybooks end in .cpy or .CPY, and programs that XCTL to each other through CICS.
"""
from rco.core.edges import file_edges, repo_facts

CBL = b"""\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. COSGN00C.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY COCOM01Y.
       COPY COSGN00.
       copy cstitl01y of copylib.
       COPY DFHAID.
      *COPY CSNOTUSE.
       PROCEDURE DIVISION.
       MAIN-PARA.
           EXEC CICS XCTL
             PROGRAM ('COADM01C')
             COMMAREA(CARDDEMO-COMMAREA)
           END-EXEC.
           CALL 'CSUTLDTC' USING A.
           CALL WS-DYNAMIC USING A.
           CALL "MQOPEN" USING A.
           DISPLAY "COPY COUNT".
"""
TARGET = b"""\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. COADM01C.
       PROCEDURE DIVISION.
           GOBACK.
"""
STEM = b"       IDENTIFICATION DIVISION.\n       PROGRAM-ID. DATEUTIL.\n"


def _repo(extra=None):
    files = {
        "app/cbl/COSGN00C.cbl": CBL,
        "app/cbl/COADM01C.cbl": TARGET,
        "app/cbl/CSUTLDTC.cbl": b"       IDENTIFICATION DIVISION.\n       PROGRAM-ID. CSUTLDTC.\n",
        "app/cpy/COCOM01Y.cpy": b"       01 CARDDEMO-COMMAREA.\n          05 X PIC X.\n",
        "app/cpy-bms/COSGN00.CPY": b"       01 COSGN0AI.\n          05 Y PIC X.\n",
        "app/cpy/CSNOTUSE.cpy": b"       01 Z PIC X.\n",
        "lib/copylib/CSTITL01Y.cpy": b"       01 T PIC X.\n",
    }
    files.update(extra or {})
    return files, repo_facts(frozenset(files), files)


def _edges(files, f, path="app/cbl/COSGN00C.cbl"):
    return file_edges(path, files[path], f)


def test_copy_call_and_cics_resolve_and_the_rest_adds_nothing():
    files, f = _repo()
    assert _edges(files, f) == (
        "app/cbl/COADM01C.cbl", "app/cbl/CSUTLDTC.cbl", "app/cpy-bms/COSGN00.CPY",
        "app/cpy/COCOM01Y.cpy", "lib/copylib/CSTITL01Y.cpy")
    # DFHAID is a system copybook, MQOPEN a library call, a commented COPY and a string name nothing


def test_copy_names_match_without_case_and_any_extension():
    files, f = _repo({"app/cpy/dfhaid": b"       01 A PIC X.\n"})
    assert "app/cpy/dfhaid" in _edges(files, f)


def test_the_including_directory_wins_over_a_unique_copy_elsewhere():
    files, f = _repo({"app/cbl/COCOM01Y.cpy": b"       01 LOCAL PIC X.\n"})
    got = _edges(files, f)
    assert "app/cbl/COCOM01Y.cpy" in got and "app/cpy/COCOM01Y.cpy" not in got


def test_a_copy_directory_beats_other_directories_and_two_unrelated_names_are_skipped():
    files, f = _repo({"other/COCOM01Y.cpy": b"       01 O PIC X.\n"})
    assert "app/cpy/COCOM01Y.cpy" in _edges(files, f)
    files, f = _repo({"a/x/BOOK.cpy": b"01 A PIC X.\n", "b/y/BOOK.cpy": b"01 B PIC X.\n",
                      "c/PROG.cbl": b"       IDENTIFICATION DIVISION.\n       PROGRAM-ID. PROG.\n       COPY BOOK.\n"})
    assert _edges(files, f, "c/PROG.cbl") == ()


def test_the_extension_order_prefers_cpy_over_cbl():
    files, f = _repo({"app/cpy/MULTI.cbl": b"01 A PIC X.\n", "app/cpy/MULTI.cpy": b"01 B PIC X.\n",
                      "app/cbl/USER.cbl": b"       PROGRAM-ID. USER.\n       COPY MULTI.\n"})
    assert _edges(files, f, "app/cbl/USER.cbl") == ("app/cpy/MULTI.cpy",)


def test_a_call_resolves_through_program_id_before_the_file_stem():
    files, f = _repo({
        "app/cbl/UTIL1.cbl": b"       IDENTIFICATION DIVISION.\n       PROGRAM-ID. DATEUTIL.\n",
        "app/cbl/BIL.cbl": b"       PROGRAM-ID. BIL.\n           CALL 'DATEUTIL'.\n           CALL 'UTIL1'.\n"})
    assert _edges(files, f, "app/cbl/BIL.cbl") == ("app/cbl/UTIL1.cbl",)


def test_a_program_id_in_quotes_and_a_nested_program_are_indexed():
    files, f = _repo({
        "x/NEST.cbl": b"       PROGRAM-ID. OUTER.\n       PROGRAM-ID. INNER.\n       END PROGRAM INNER.\n       END PROGRAM OUTER.\n",
        "x/Q.cbl": b"       PROGRAM-ID. 'QUOTED'.\n",
        "x/USE.cbl": b"       PROGRAM-ID. USE.\n           CALL 'INNER'.\n           EXEC CICS LINK PROGRAM('QUOTED') END-EXEC.\n"})
    assert _edges(files, f, "x/USE.cbl") == ("x/NEST.cbl", "x/Q.cbl")


def test_free_format_and_a_copy_in_a_comment():
    src = (b">>SOURCE FORMAT FREE\nprogram-id. FREEONE.\n*> copy HIDDEN.\ncopy 'SHARED'.\n"
           b"call \"FREETWO\" using x. *> copy ALSOHIDDEN\n")
    files, f = _repo({"f/FREEONE.cob": src, "f/SHARED.cpy": b"01 S PIC X.\n", "f/HIDDEN.cpy": b"01 H PIC X.\n",
                      "f/FREETWO.cob": b">>SOURCE FORMAT FREE\nprogram-id. FREETWO.\n"})
    assert _edges(files, f, "f/FREEONE.cob") == ("f/FREETWO.cob", "f/SHARED.cpy")


def test_a_repo_without_cobol_adds_no_facts():
    f = repo_facts(frozenset({"a.py"}), {"a.py": b""})
    assert not f.cobol_books and not f.cobol_programs
