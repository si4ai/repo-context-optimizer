"""COBOL code contract (rco.lang.cobol.extract), card 1371.

The fixed-format text is cut from aws-samples/aws-mainframe-modernization-carddemo at
59cc6c2fd7ebd7ef7925cad552a01a4b8b6e4d5e (Apache-2.0): app/cbl/COSGN00C.cbl and
app/cpy/COCOM01Y.cpy, shortened where marked. The free-format and nested-program text is written here.
"""
from rco.core.model import Kind, SourceFile
from rco.lang.cobol.extract import CobolExtractor, source

SIGNON = """\
      ******************************************************************
      * Program     : COSGN00C.CBL
      * Function    : Signon Screen for the CardDemo Application
      ******************************************************************
       IDENTIFICATION DIVISION.
       PROGRAM-ID. COSGN00C.
       AUTHOR.     AWS.

       DATA DIVISION.
       WORKING-STORAGE SECTION.

       01 WS-VARIABLES.
         05 WS-PGMNAME                 PIC X(08) VALUE 'COSGN00C'.
         05 WS-ERR-FLG                 PIC X(01) VALUE 'N'.
           88 ERR-FLG-ON                         VALUE 'Y'.
         05 WS-RESP-CD                 PIC S9(09) COMP VALUE ZEROS.

       COPY COCOM01Y.
       COPY COSGN00.
      *COPY DFHATTR.

       LINKAGE SECTION.
       01  DFHCOMMAREA.
         05  LK-COMMAREA                           PIC X(01)
             OCCURS 1 TO 32767 TIMES DEPENDING ON EIBCALEN.

      *----------------------------------------------------------------*
      *                      PROCEDURE DIVISION
      *----------------------------------------------------------------*
       PROCEDURE DIVISION.
       MAIN-PARA.

           SET ERR-FLG-OFF TO TRUE.

      *----------------------------------------------------------------*
      *                      PROCESS-ENTER-KEY
      *----------------------------------------------------------------*
       PROCESS-ENTER-KEY.

           EXEC CICS XCTL
             PROGRAM ('COADM01C')
           END-EXEC.
       SEND-SIGNON-SCREEN.
           MOVE 'Wrong Password. Try again ...' TO
                WS-MESSAGE
           .
"""

COMMAREA = """\
      * Communication area for CardDemo application programs
       01 CARDDEMO-COMMAREA.
          05 CDEMO-GENERAL-INFO.
             10 CDEMO-FROM-TRANID             PIC X(04).
             10 CDEMO-USER-TYPE               PIC X(01).
                88 CDEMO-USRTYP-ADMIN         VALUE 'A'.
          05 CDEMO-CUSTOMER-INFO.
             10 CDEMO-CUST-ID                 PIC 9(09).
"""

FREE = """\
>>SOURCE FORMAT FREE
*> A free-format adder.
IDENTIFICATION DIVISION.
PROGRAM-ID. ADDER.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 WS-TOTAL PIC 9(4) VALUE 0. *> running sum
77 WS-FLAG PIC X.
LINKAGE SECTION.
01 LK-A PIC 9(4).
01 LK-OUT PIC 9(5).
PROCEDURE DIVISION USING LK-A RETURNING LK-OUT.
*> add the two
MAIN-PARA.
    DISPLAY "a period. inside a string"
    GOBACK.
ENTRY "ADDER2" USING LK-A.
END PROGRAM ADDER.
"""

NESTED = """\
000100* Nested program
000200 IDENTIFICATION DIVISION.
000300 PROGRAM-ID. OUTER.
000400 DATA DIVISION.
000500 WORKING-STORAGE SECTION.
000600 01  MSG   PIC X(30) VALUE 'A LONG LITERAL THAT RUNS ON
000700-    ' TO THE NEXT LINE'.
000900 PROCEDURE DIVISION.
001000 MAIN SECTION.
001100 START-IT.
001200     STOP RUN.
001600 IDENTIFICATION DIVISION.
001700 PROGRAM-ID. INNER.
001800 PROCEDURE DIVISION.
001900 GO-IT.
002000     DISPLAY 'x'.
002100 END PROGRAM INNER.
002200 END PROGRAM OUTER.
"""


def _mod(path, text):
    (mod,) = CobolExtractor().extract(SourceFile(path, "b", text.encode()))
    return mod


def _kids(node):
    return {(c.kind.value, c.name): c for c in node.children}


def test_the_extensions_are_cobol_in_any_case():
    ex = CobolExtractor()
    for p in ("a.cob", "a.CBL", "a.Cbl", "a.cobol", "a.CPY", "dir/a.copy", "a.COPY"):
        assert ex.claims(p), p
    assert not ex.claims("a.c") and not ex.claims("a.cbl.txt")


def test_a_program_has_its_signature_paragraphs_and_linkage_items():
    mod = _mod("app/cbl/COSGN00C.cbl", SIGNON)
    assert mod.kind is Kind.SRCMODULE and dict(mod.attrs) == {"format": "fixed", "lang": "cobol"}
    (prog,) = mod.children
    assert (prog.kind, prog.name, prog.sig) == (Kind.CLASS, "COSGN00C", "")
    assert prog.doc == "Program     : COSGN00C.CBL"
    k = _kids(prog)
    assert [n for (kind, n) in k if kind == "procedure"] == ["MAIN-PARA", "PROCESS-ENTER-KEY", "SEND-SIGNON-SCREEN"]
    assert k[("procedure", "PROCESS-ENTER-KEY")].doc == "PROCESS-ENTER-KEY"
    link = k[("field", "DFHCOMMAREA")]
    assert dict(link.attrs) == {"group": "1", "section": "linkage"} and link.children == ()


def test_level_01_and_77_items_are_fields_with_their_pic_and_88_levels_are_skipped():
    prog = _mod("a.cbl", SIGNON).children[0]
    fields = [(c.name, c.sig, dict(c.attrs)) for c in prog.children if c.kind is Kind.FIELD]
    assert fields == [("WS-VARIABLES", "", {"group": "1", "section": "working-storage"}),
                      ("DFHCOMMAREA", "", {"group": "1", "section": "linkage"})]


def test_a_commented_out_copy_and_a_sequence_area_are_not_code():
    _, s = source(SIGNON)
    assert "DFHATTR" not in s.nc and "COPY COCOM01Y" in s.nc
    _, s = source(NESTED)
    assert "000100" not in s.nc and "NESTED" not in s.nc.upper() and "OUTER" in s.nc


def test_a_copybook_gives_its_top_level_record():
    mod = _mod("app/cpy/COCOM01Y.cpy", COMMAREA)
    (rec,) = mod.children
    assert (rec.kind, rec.name, rec.children) == (Kind.FIELD, "CARDDEMO-COMMAREA", ())
    assert dict(rec.attrs) == {"group": "1"}
    assert rec.doc == "Communication area for CardDemo application programs"


def test_free_format_by_directive_with_entry_and_returning():
    mod = _mod("adder.cob", FREE)
    assert dict(mod.attrs)["format"] == "free"
    (prog,) = mod.children
    assert prog.name == "ADDER" and prog.sig == "USING LK-A RETURNING LK-OUT"
    k = _kids(prog)
    assert ("procedure", "MAIN-PARA") in k and k[("procedure", "MAIN-PARA")].doc == "add the two"
    assert dict(k[("procedure", "ADDER2")].attrs) == {"entry": "1"} and k[("procedure", "ADDER2")].sig == "(USING LK-A)"
    assert k[("field", "WS-FLAG")].sig == "PIC X" and k[("field", "WS-FLAG")].doc == ""
    assert dict(k[("field", "LK-A")].attrs) == {"section": "linkage"}
    assert "a period" not in source(FREE)[1].code  # a string is masked, so its period ends nothing


def test_free_format_is_guessed_when_the_columns_break():
    text = "IDENTIFICATION DIVISION.\nPROGRAM-ID. GUESS.\nPROCEDURE DIVISION.\nGO-ON.\n    GOBACK.\n"
    mod = _mod("guess.cbl", text)
    assert dict(mod.attrs)["format"] == "free"
    assert _kids(mod.children[0]) == {("procedure", "GO-ON"): _kids(mod.children[0])[("procedure", "GO-ON")]}


def test_nested_programs_and_a_continued_literal():
    mod = _mod("outer.cbl", NESTED)
    assert [c.name for c in mod.children] == ["OUTER", "INNER"]
    outer, inner = mod.children
    assert _kids(outer)[("field", "MSG")].sig == "PIC X(30)"
    assert [c.name for c in outer.children if c.kind is Kind.PROCEDURE] == ["MAIN", "START-IT"]
    assert dict(_kids(outer)[("procedure", "MAIN")].attrs) == {"kind": "section"}
    assert [c.name for c in inner.children] == ["GO-IT"]


def test_a_file_that_is_not_a_program_still_shows_by_path():
    mod = _mod("odd.cbl", "this is not cobol at all\n")
    assert mod.kind is Kind.SRCMODULE and mod.name == "odd.cbl" and mod.children == ()
