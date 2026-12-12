"""Only rco.core.textio chooses a codec error handler, opens sqlite, runs a subprocess
in text mode, or writes to stdout, stderr or a text file. New code that does one of
these outside the boundary fails here."""
from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "rco"
BOUNDARY = SRC / "core" / "textio.py"
STREAMS = {"sys.stdout", "sys.stderr", "sys.__stdout__", "sys.__stderr__"}


def _mode(call: ast.Call) -> str:
    if len(call.args) > 1:
        return ast.unparse(call.args[1])
    for k in call.keywords:
        if k.arg == "mode":
            return ast.unparse(k.value)
    return "'r'"


def _violations(path: Path) -> list[str]:
    out = []
    for n in ast.walk(ast.parse(path.read_bytes())):
        if not isinstance(n, ast.Call):
            continue
        fn = ast.unparse(n.func)
        kw = {k.arg for k in n.keywords}
        args = [ast.unparse(a) for a in n.args]
        why = None
        if fn == "print":
            why = "print"
        elif fn == "sqlite3.connect":
            why = "sqlite3.connect"
        elif fn.endswith(".write_text"):
            why = "write_text"
        elif (fn == "open" or fn.endswith(".open")) and any(c in _mode(n) for c in "wax") and "b" not in _mode(n):
            why = "open in text write mode"
        elif fn in ("sys.stdout.write", "sys.stderr.write", "sys.stdout.buffer.write",
                    "sys.stderr.buffer.write"):
            why = fn
        elif isinstance(n.func, ast.Attribute) and n.func.attr in ("decode", "encode") and not (
                # tiktoken.Encoding.encode(text, ...): not a text codec
                n.func.attr == "encode" and n.args and not isinstance(n.args[0], ast.Constant)
                and ast.unparse(n.func.value) in ("_enc", "enc")):
            why = f"{n.func.attr}"
        elif fn.endswith(".read_text") or fn == "read_text":
            why = "read_text"
        elif fn in ("sys.stdin.read",):
            why = "sys.stdin.read"
        elif fn == "json.dumps" and any(
                k.arg == "ensure_ascii" and isinstance(k.value, ast.Constant) and k.value.value is False
                for k in n.keywords):
            why = "json.dumps(ensure_ascii=False)"
        elif (fn.startswith("subprocess.") or fn in ("os.popen",)) and (
                kw & {"text", "universal_newlines", "encoding", "errors"}):
            why = "subprocess in text mode"
        elif fn.startswith("os.fdopen") or fn.startswith("io.TextIOWrapper"):
            why = fn
        if why:
            out.append(f"{path.relative_to(SRC)}:{n.lineno}: {why}")
    return out


def test_no_text_boundary_bypass():
    found = []
    for path in sorted(SRC.rglob("*.py")):
        if path == BOUNDARY:
            continue
        found += _violations(path)
    assert found == [], "\n".join(found)


def test_boundary_module_imports_nothing_from_rco():
    tree = ast.parse(BOUNDARY.read_bytes())
    mods = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert not any("rco" in m for m in mods), mods

"""No outside text (file names, file bodies, string literals, commit messages, authors)
crashes rco with an encoding error, on any command and either --format.

The fixture is built with git plumbing (hash-object, update-index, commit-tree), so a
file name with an invalid byte exists on Windows too, where the filesystem cannot hold one.
"""

import argparse
import json
import os
import subprocess
from pathlib import Path

import pytest

from rco import cli
from rco.core import textio

GIT_ENV = {
    "GIT_AUTHOR_NAME": "Auth\udcffor",
    "GIT_COMMITTER_NAME": "comm\udcfeitter",
    "GIT_AUTHOR_EMAIL": "a@example.com",
    "GIT_COMMITTER_EMAIL": "c@example.com",
}


def _git_raw(repo: Path, *args: bytes | str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    env = {**os.environ, **GIT_ENV}
    return subprocess.run([b"git", b"-C", os.fsencode(repo), *[a if isinstance(a, bytes) else a.encode() for a in args]],
                          input=stdin, capture_output=True, env=env)


def _git(repo: Path, *args: bytes | str, stdin: bytes | None = None) -> bytes:
    p = _git_raw(repo, *args, stdin=stdin)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def _fs_has(repo: Path, name: bytes) -> bool:
    return os.path.lexists(os.fsencode(repo) + b"/" + name)


def _blob(repo: Path, data: bytes) -> bytes:
    return _git(repo, "hash-object", "-w", "--stdin", stdin=data)


def _stage(repo: Path, entries: dict[bytes, bytes]) -> None:
    info = b"".join(b"100644 " + _blob(repo, data) + b"\t" + name + b"\n" for name, data in entries.items())
    _git(repo, "update-index", "--add", "--index-info", stdin=info)


@pytest.fixture
def odd_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "odd"
    repo.mkdir()
    _git(repo, "init", "-q")
    _stage(repo, {b"a.py": b"def a():\n    return 1\n",
                  b"tests/test_a.py": b"def test_a():\n    assert True\n"})
    base_tree = _git(repo, "write-tree")
    base = _git(repo, "commit-tree", base_tree, "-m", "base")
    _stage(repo, {
        b"caf\xe9.py": b"def caf():\n    return 2\n",          # non-UTF-8 file name
        b"lit.py": b'S = "\\udcff"\nT = "\\udce2"\nU = "\\ud800"\n\n\ndef lit():\n    return S\n',
        b"latin.txt": b"caf\xe9 body \xff\n",                    # non-UTF-8 file body
        b"tests/test_b.py": b"from lit import lit\n\n\ndef test_b():\n    assert lit()\n",
        b"fpmod.py": b"def f(text, arg):\n    return text + arg\n",
    })
    head_tree = _git(repo, "write-tree")
    head = _git(repo, "commit-tree", head_tree, "-p", base, "-m", "odd bytes")
    # the commit message gets an invalid byte too (the author names already have one)
    raw = _git(repo, "cat-file", "commit", head)
    assert b"odd bytes" in raw
    raw = raw.replace(b"odd bytes", b"odd \xff bytes")
    new = _git(repo, "hash-object", "-t", "commit", "-w", "--literally", "--stdin", stdin=raw + b"\n")
    _git(repo, "update-ref", "HEAD", new)
    # Put the committed files on disk. macOS file systems refuse a non-UTF-8
    # file name ("Illegal byte sequence"), so check out one path at a time and
    # leave such a path in the index and the commits only: rco reads tracked
    # content from git objects, and the odd file body (latin.txt) is on disk
    # on every OS.
    for name in filter(None, _git(repo, "ls-files", "-z").split(b"\0")):
        # The name goes on stdin, not in argv: Windows decodes argv as UTF-8 and
        # rejects the non-UTF-8 name before git runs.
        p = _git_raw(repo, b"checkout-index", b"-f", b"-z", b"--stdin", stdin=name + bytes([0]))
        if p.returncode != 0:
            assert b"Illegal byte sequence" in p.stderr and not _fs_has(repo, name), p.stderr
    return repo


def _commands() -> list[str]:
    parser = cli.make_parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return sorted(sub.choices)


def _invocations(cmd: str) -> list[list[str]]:
    if cmd in ("diff", "tests"):
        return [[cmd, "HEAD~1", "HEAD"]]
    if cmd == "merge-check":
        return [[cmd, "HEAD", "--onto", "HEAD~1"]]
    if cmd == "verify":
        return [[cmd, "--help-text"]]
    if cmd == "fingerprint":
        return [[cmd, "--call", "fpmod:f", "--key", "k", "--dir", ".", "--path", "."]]
    return [[cmd]]


def _cases() -> list[tuple[str, str]]:
    return [(cmd, fmt) for cmd in _commands() for fmt in ("json", "markdown") for _ in _invocations(cmd)]


def _args(cmd: str, fmt: str) -> list[str]:
    inv = _invocations(cmd)[0]
    return [*inv, "--format", fmt]


@pytest.mark.parametrize(("cmd", "fmt"), _cases())
def test_every_command_survives_odd_bytes(odd_repo: Path, cmd: str, fmt: str, capsysbinary, monkeypatch):
    monkeypatch.chdir(odd_repo)
    monkeypatch.delenv("RCO_DEBUG", raising=False)
    code = cli.main(_args(cmd, fmt))
    out, err = capsysbinary.readouterr()
    assert b"internal error" not in err, err[-600:]
    assert code != 3, (code, err[-600:])
    out.decode("utf-8")
    err.decode("utf-8")


ODD = ["plain", "caf\u00e9", "caf\udce9", "\udcff", "\ud800", "\udc00x", "\udcc2\udcbb"]


@pytest.mark.parametrize("s", ODD)
def test_store_key_round_trip(s: str):
    stored = textio.path_to_store(s)
    assert textio.path_from_store(stored) == s
    if not textio.has_surrogates(s):
        assert isinstance(stored, str)
    else:
        assert isinstance(stored, bytes) and stored.startswith(b"\xff")


@pytest.mark.parametrize("s", ODD)
def test_display_and_json_are_utf8(s: str):
    textio.to_display(s).encode("utf-8")
    dumped = textio.json_text({"k": s}, ensure_ascii=False)
    dumped.encode("utf-8")
    assert json.loads(dumped) == {"k": s}


def test_valid_text_is_unchanged_by_display_and_json():
    s = "caf\u00e9"
    assert textio.to_display(s) == s
    assert textio.json_text({"k": s}, ensure_ascii=False) == json.dumps({"k": s}, ensure_ascii=False)
