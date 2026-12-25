"""SQL schema: tables, views, columns, indexes, procedures (step 2).

A small tokenizer plus a reader for CREATE statements; no SQL engine and
no dialect switch. It reads MySQL, PostgreSQL and SQLite DDL:

- CREATE [TEMPORARY] TABLE: TABLE with COLUMN and INDEX children. A
  TEMPORARY table is scratch space, not schema, and is skipped.
- CREATE VIEW: VIEW with COLUMN children from the explicit column list,
  else from the names in the top-level SELECT list.
- CREATE [UNIQUE] INDEX ... ON t: an INDEX child of table t when t is
  created in the same file. An index on a table defined elsewhere is
  not part of this file's Tree.
- CREATE PROCEDURE / FUNCTION: PROCEDURE, sig `(IN a INT, OUT b TEXT)`,
  plus ` RETURNS T` for a function.
- PRIMARY KEY (a,b) as a table constraint is the INDEX named `PRIMARY`
  with sig `PRIMARY (a,b)`. An unnamed UNIQUE takes its first column's
  name (the MySQL rule).

Identifiers (table, view, column, index, procedure and parameter names)
are lower-cased unless quoted; a quoted name keeps its case and loses its
quotes. In a sig every bare word is upper-case, except unquoted
identifiers inside a CHECK clause, which are lower-cased. String literals
and quoted names are kept as written, commas take no space, and the rest
is single-spaced. DEFAULT goes to attrs `default`; COMMENT 'x' goes to doc,
else the first line of the `--` comment block right above the name, else
a `--` comment that ends the same line.

DELIMITER lines (the mysql client directive) are understood, and
$tag$ bodies are skipped as strings. ALTER TABLE, triggers, sequences,
types and foreign keys are not part of the Tree yet.

Pure and never raises: an unterminated string, quoted name or block
comment, or an unclosed parenthesis in a statement it reads, gives one
FILE node with attrs error=parse.
"""
from __future__ import annotations

from rco.lang.sql.extract.tokenizer import (
    _CHECK_KEYWORDS,
    _DELIM,
    _DOLLAR,
    _NUM,
    _PUNCT2,
    _ParseError,
    _TIGHT_AFTER,
    _TIGHT_BEFORE,
    _Tok,
    _WORD,
    _comment_text,
    _first_line,
    _ident,
    _is_p,
    _is_w,
    _render,
    _tokenize,
    _unquote,
)
from rco.lang.sql.extract.reader import _Reader, _group_seps, _split, _take_expr
from rco.lang.sql.extract.create_statements import (
    _ALIAS_STOP,
    _MODES,
    _RET_STOP,
    _TABLE_CONSTRAINT,
    _cols,
    _column,
    _create,
    _index_from_constraint,
    _options_comment,
    _param,
    _routine,
    _skip_definer,
    _table_body,
    _view_columns,
)
from rco.lang.sql.extract.extractor import SqlExtractor, parse

__all__ = [
    "SqlExtractor",
    "_ALIAS_STOP",
    "_CHECK_KEYWORDS",
    "_DELIM",
    "_DOLLAR",
    "_MODES",
    "_NUM",
    "_PUNCT2",
    "_ParseError",
    "_RET_STOP",
    "_Reader",
    "_TABLE_CONSTRAINT",
    "_TIGHT_AFTER",
    "_TIGHT_BEFORE",
    "_Tok",
    "_WORD",
    "_cols",
    "_column",
    "_comment_text",
    "_create",
    "_first_line",
    "_group_seps",
    "_ident",
    "_index_from_constraint",
    "_is_p",
    "_is_w",
    "_options_comment",
    "_param",
    "_render",
    "_routine",
    "_skip_definer",
    "_split",
    "_table_body",
    "_take_expr",
    "_tokenize",
    "_unquote",
    "_view_columns",
    "parse",
]

SqlExtractor.__module__ = "rco.lang.sql.extract"
