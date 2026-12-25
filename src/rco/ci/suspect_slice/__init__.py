"""symbol-level slices of the files rco suspects flags (for RCO 0.3.3).

A file-level slice sends every flagged file whole to a reviewer. A symbol-level
slice sends only the code around each finding:

- a file of SMALL_FILE lines or fewer is sent whole;
- in Python, the innermost function, method or class that holds the finding
  line (from the ast module), plus the same-file functions that call it or
  that it calls (1 hop), and the module's leading imports when they are short;
- in another code file with braces (JavaScript, TypeScript, Go, Rust, Java and similar), the same, with
  symbol spans read from the code mask of rco.lang.engine (strings and
  comments blanked, brace depth known);
- in any other file, or for a finding outside every symbol, WINDOW lines
  either side of the finding.

ranges that overlap or touch merge. A file keeps at most MAX_FILE_LINES lines
and the whole slice at most MAX_TOTAL_LINES: 1-hop neighbours go first, then
wide symbols shrink to a window around their findings. Every finding line
stays in the slice. Output blocks are headed "=== path:start-end" with the
file's own 1-based line numbers.

    from rco.ci.suspect_slice import slice_texts
    sl = slice_texts(texts, hits)          # texts: path -> text, hits: path -> [lines]
    sl.text, sl.ranges, sl.lines
"""

from __future__ import annotations

from .symbols import (
    HEADER_LINES,
    Sym,
    _above,
    python_symbols,
    _JS_FUNC,
    _JS_ARROW,
    _JS_METHOD,
    _JS_CLASS,
    _FN,
    _TYPE,
    _C_FUNC,
    _NOT_NAME,
    _CALL,
    _after_params,
    _body_brace,
    _brace_symbols,
    symbols_of,
    header_end,
)
from .ranges import (
    SMALL_FILE,
    WINDOW,
    MAX_FILE_LINES,
    MAX_TOTAL_LINES,
    Span,
    Slice,
    merge,
    _size,
    _window,
    file_ranges,
    _cap_file,
    slice_texts,
)
from .report import SLICE_MODES, head_texts, SliceReport, with_slice

__all__ = [
    "SMALL_FILE",
    "WINDOW",
    "HEADER_LINES",
    "MAX_FILE_LINES",
    "MAX_TOTAL_LINES",
    "Sym",
    "Span",
    "Slice",
    "_above",
    "python_symbols",
    "_JS_FUNC",
    "_JS_ARROW",
    "_JS_METHOD",
    "_JS_CLASS",
    "_FN",
    "_TYPE",
    "_C_FUNC",
    "_NOT_NAME",
    "_CALL",
    "_after_params",
    "_body_brace",
    "_brace_symbols",
    "symbols_of",
    "header_end",
    "merge",
    "_size",
    "_window",
    "file_ranges",
    "_cap_file",
    "slice_texts",
    "SLICE_MODES",
    "head_texts",
    "SliceReport",
    "with_slice",
]
