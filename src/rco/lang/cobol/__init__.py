"""COBOL: extract.py and edges.py (card 1371). The LANGUAGE spec is in rco.registry (see rco.lang).

Files: `.cob .cbl .cobol .cpy .copy`, in lower or upper case (`.cpy` and
`.copy` are copybooks). Source format per file: a `>>SOURCE FORMAT` (or
Micro Focus `$SET SOURCEFORMAT`) directive wins from its line on; otherwise
fixed, unless more than a tenth of the code lines break the fixed columns
(a character in column 7 that is no indicator). Fixed: columns 1-6 and 73
on are dropped, column 7 `*` and `/` make a comment line, `-` a
continuation and `D` a debug line. Both formats: `*>` starts a comment.

Tree (extract.py): per program its PROGRAM-ID, with PROCEDURE DIVISION
USING/RETURNING as the signature; the PROCEDURE DIVISION sections and
paragraphs as the callable units; ENTRY points; the LINKAGE SECTION level
01 and 77 items (the public interface) with their PIC, and the level 01
items of the other sections, marked with their section. A copybook gives
its top-level data items (a record with its next level as fields) and any
paragraphs. Doc: the comment line above a unit. Bodies are dropped.

Edges (edges.py): `COPY name [OF|IN lib]` to the copybook, by name without
case, trying `.cpy .copy .cbl .cob .cobol` and no extension: in the
including file's directory, then in a directory named cpy, copy, copybook,
copybooks, copylib or inc (the nearest; a `lib` names the directory first),
then the one directory of the repo that holds the name. `CALL "literal"`,
and `EXEC CICS LINK` and `XCTL` with `PROGRAM('literal')`, to the file whose
PROGRAM-ID is that name (one index over the repo), else the program file of
that stem. A call by data name, a system routine or a library call adds no
edge. COPY REPLACING and EXEC SQL are not read.

Tests: a file in a `test` or `tests` directory, or named `TEST*`, `*TEST`,
`test_*`, `*_test` or `*-test`.
"""
