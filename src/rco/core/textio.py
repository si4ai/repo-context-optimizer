"""The one text boundary: how outside bytes become str, and how str leaves rco.

Rule
----
1. Ingest. Bytes from outside the process (git output, file names, file bodies,
   subprocess output) become str through `decode_outside`: UTF-8 with
   surrogateescape. An invalid byte b becomes the lone surrogate U+DC00+b, so no
   byte is lost and `encode_outside` gives the bytes back.
2. Display and JSON. A lone surrogate cannot be encoded as UTF-8, and it is not
   valid JSON text either. `to_display` rewrites each lone surrogate as the six
   ASCII characters ``\\udcxx``; JSON output spells it as the JSON escape
   ``\\udcff`` (json.dumps does this itself once the text is ASCII-safe to
   encode). Text without lone surrogates is unchanged, so every existing output
   byte and hash stays the same.
3. Store. A key (a path, a module name) kept in sqlite goes in through
   `path_to_store` and comes back through `path_from_store`. A key without a lone
   surrogate is str and stored as TEXT, as before. A key with one is a BLOB:
   a marker (starting with 0xFF, which valid UTF-8 never contains) plus the
   UTF-16-BE form of the key, which spells every lone surrogate, U+D800..U+DC7F
   from string literals included. sqlite never compares a BLOB equal to a TEXT
   value, so the forms cannot collide and older rows still match. Connections
   from `sqlite_connect` convert declared TEXT columns back on read.

Only this module chooses an encode or decode error handler, opens sqlite, or
writes to stdout, stderr or a text file. tests/test_textio_boundary.py fails
when other code does.
"""
from __future__ import annotations

import codecs
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import IO, Any

_ANY_SURROGATE = re.compile("[\ud800-\udfff]")

def has_surrogates(s: str) -> bool:
    return _ANY_SURROGATE.search(s) is not None


# --- 1. ingest -----------------------------------------------------------------

def decode_outside(data: bytes, *, strip_bom: bool = False) -> str:
    """str for bytes from git, the filesystem or a subprocess; lossless (surrogateescape).
    strip_bom: drop a leading UTF-8 byte-order mark, as utf-8-sig does."""
    if strip_bom and data.startswith(codecs.BOM_UTF8):
        data = data[len(codecs.BOM_UTF8):]
    return data.decode("utf-8", "surrogateescape")


def read_outside(path: str | Path) -> bytes:
    """The bytes of a file on disk (config, hooks, manifests), for `decode_outside`."""
    return Path(path).read_bytes()


def normalize_newlines(s: str) -> str:
    """s with universal newlines applied, as a text-mode read did: CRLF and a lone CR
    become LF. Use it on decoded outside text whose line endings must not change a hash
    or a comparison (the fingerprint corpus)."""
    if "\r" not in s:
        return s
    return s.replace("\r\n", "\n").replace("\r", "\n")


def read_stdin() -> str:
    """Text piped to rco, decoded like every other outside byte string.
    A text-only stdin (a test's StringIO) is already str."""
    buf = getattr(sys.stdin, "buffer", None)
    if buf is None:
        return sys.stdin.read()
    return decode_outside(buf.read())


def encode_outside(s: str) -> bytes:
    """The bytes `decode_outside` read; lossless."""
    return s.encode("utf-8", "surrogateescape")


def key_bytes(s: str) -> bytes:
    """Bytes that identify s for a hash or a byte-pattern search. Valid text is its UTF-8.
    Text with a lone surrogate is the marked UTF-16-BE form (see Store), so no crash and
    no clash with valid UTF-8."""
    if not has_surrogates(s):
        return s.encode("utf-8")
    return _MARK + s.encode("utf-16-be", "surrogatepass")


def run_outside(argv, **kw):
    """subprocess.run for git, gh and tools, capturing bytes. Callers read
    `.stdout` / `.stderr` through `decode_outside`. Text mode is not offered: it
    decodes with the locale encoding and fails on invalid bytes."""
    import subprocess
    if kw.get("text") or kw.get("universal_newlines") or "encoding" in kw or "errors" in kw:
        raise TypeError("run_outside captures bytes; decode them with decode_outside")
    return subprocess.run(argv, capture_output=True, **kw)


# --- 2. display and JSON -------------------------------------------------------

def to_display(s: str) -> str:
    """s with each lone surrogate written as the ASCII escape ``\\udcxx``."""
    if not has_surrogates(s):
        return s
    return s.encode("utf-8", "backslashreplace").decode("utf-8")


def display_bytes(s: str) -> bytes:
    """UTF-8 of `to_display(s)`."""
    return to_display(s).encode("utf-8")


def json_text(obj: Any, **kw: Any) -> str:
    """json.dumps(obj, **kw) that is safe to encode as UTF-8. When obj holds a lone
    surrogate, the dump is ASCII, with non-ASCII written as the JSON ``\\uXXXX`` escape
    (json.loads reads it back unchanged). Otherwise the caller's own options apply."""
    text = json.dumps(obj, **{"ensure_ascii": False, **kw})
    if not has_surrogates(text):
        return text
    return json.dumps(obj, **{**kw, "ensure_ascii": True})


def json_bytes(obj: Any, **kw: Any) -> bytes:
    """UTF-8 of `json_text`."""
    return json_text(obj, **kw).encode("utf-8")


class Output:
    """The one writer for stdout, stderr and report or text files."""

    @staticmethod
    def stdout(data: bytes | str, *, end: str = "") -> None:
        b = (data if isinstance(data, bytes) else display_bytes(data)) + display_bytes(end)
        sys.stdout.buffer.write(b)
        sys.stdout.buffer.flush()

    @staticmethod
    def stderr(text: str, *, end: str = "\n") -> None:
        sys.stderr.buffer.write(display_bytes(text + end))
        sys.stderr.buffer.flush()

    @staticmethod
    def write_file(path: Path | str, data: bytes | str, *, append: bool = False) -> None:
        b = data if isinstance(data, bytes) else display_bytes(data)
        with open(path, "ab" if append else "wb") as f:
            f.write(b)


# --- 3. store ------------------------------------------------------------------

# A stored key with a lone surrogate is a BLOB: MARK + UTF-16-BE of the key. UTF-16 code
# units are exactly the surrogate range, so this is lossless for every lone surrogate,
# including U+D800..U+DC7F from string literals. MARK starts with 0xFF, which valid UTF-8
# never contains, and the value is a BLOB while plain keys are TEXT, so it cannot collide
# with a key written before or a key without surrogates.
_MARK = b"\xffrco\x00"


def path_to_store(s: str) -> str | bytes:
    """The sqlite parameter for a key: str when valid UTF-8, else the marked UTF-16-BE blob."""
    if not has_surrogates(s):
        return s
    return _MARK + s.encode("utf-16-be", "surrogatepass")


def path_from_store(v: str | bytes) -> str:
    """The key a sqlite TEXT column holds."""
    if isinstance(v, bytes):
        if v.startswith(_MARK):
            return v[len(_MARK):].decode("utf-16-be", "surrogatepass")
        return decode_outside(v)
    return v


sqlite3.register_converter("TEXT", path_from_store)


def _params(parameters: Any) -> Any:
    if isinstance(parameters, dict):
        return {k: path_to_store(v) if isinstance(v, str) else v for k, v in parameters.items()}
    return tuple(path_to_store(v) if isinstance(v, str) else v for v in parameters)


class _Cursor(sqlite3.Cursor):
    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        return super().execute(sql, _params(parameters))

    def executemany(self, sql: str, parameters: Any, /) -> sqlite3.Cursor:
        return super().executemany(sql, [_params(p) for p in parameters])


class _Connection(sqlite3.Connection):
    def cursor(self, factory: type[sqlite3.Cursor] = _Cursor) -> sqlite3.Cursor:
        return super().cursor(factory)

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        return super().execute(sql, _params(parameters))

    def executemany(self, sql: str, parameters: Any, /) -> sqlite3.Cursor:
        return super().executemany(sql, [_params(p) for p in parameters])


def sqlite_connect(database: str, **kw: Any) -> sqlite3.Connection:
    """sqlite3.connect with the store key codec: str parameters with a lone surrogate
    are bound as the marked UTF-16-BE blob, and declared TEXT columns read back as str."""
    kw.setdefault("detect_types", sqlite3.PARSE_DECLTYPES)
    kw.setdefault("factory", _Connection)
    return sqlite3.connect(database, **kw)
