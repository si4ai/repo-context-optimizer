"""`rco fingerprint`: a hash per key of a function's output over a fixed corpus."""
import hashlib
import json
import sys

import pytest

from rco import cli
from rco.ci import fingerprint
from rco.ci import fingerprint_run as run
from rco.ci.affected import affected
from rco.core import fixture
from rco.core.config import Fingerprint

LIB = "def scan(text, arg):\n    return (text.upper() if arg == 'up' else text.lower(), len(text))\n"
TREE = {
    "src/lib/__init__.py": "",
    "src/lib/engine.py": LIB,
    "tests/data.txt": "Hello World\n",
    "tests/test_a.py": "def test_a():\n    assert 'quoted string' != 'x'\n",
}


def _cfg(**kw):
    base = {"path": ["src"], "call": "lib.engine:scan", "fields": [], "keys_from": [],
            "keys": ["up", "low"], "dir": "tests", "py_strings": False, "generate": 0, "seed": 0,
            "pieces": ["a"], "max_pieces": 40}
    return {**base, **kw}


def _tree(tmp_path, files=TREE):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


def _forget():
    for m in [m for m in sys.modules if m == "lib" or m.startswith("lib.")]:
        del sys.modules[m]


@pytest.fixture(autouse=True)
def _clean_modules(monkeypatch):
    """The helper imports `lib` from the tree it is given: no test leaves one behind."""
    monkeypatch.setattr(sys, "path", list(sys.path))
    _forget()
    yield
    _forget()


def _fresh(monkeypatch):
    _forget()


def test_corpus_is_each_file_then_its_string_constants_then_the_generated_texts(tmp_path):
    _tree(tmp_path)
    got = run.texts(tmp_path, "tests", True, 3, 7, ["x", "y"], 4)
    assert got[0] == "Hello World\n"
    assert got[1].startswith("def test_a")
    assert "quoted string" in got[2:-3]
    assert len(got) == len(run.texts(tmp_path, "tests", True, 3, 7, ["x", "y"], 4))
    assert got[-3:] == run.texts(tmp_path, "tests", False, 3, 7, ["x", "y"], 4)[-3:]
    assert all(set(t) <= {"x", "y"} and 1 <= len(t) <= 4 for t in got[-3:])


@pytest.mark.parametrize("ending", [b"\r\n", b"\r"])
def test_crlf_or_cr_corpus_files_give_the_lf_corpus_and_the_lf_fingerprint(tmp_path, monkeypatch, ending):
    """Corpus files read as a text-mode read did (universal newlines), so a checkout that
    writes CRLF (Windows) gets the same corpus and the same hash as one that writes LF."""
    _fresh(monkeypatch)
    lf = {
        "src/lib/__init__.py": b"",
        "src/lib/engine.py": LIB.encode(),
        "tests/data.txt": b"Hello World\nline2\n",
        "tests/test_a.py": b'def test_a():\n    S = """x\ny"""\n',
    }
    for name, data in lf.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data.replace(b"\n", ending) if name.startswith("tests/") else data)
    assert (tmp_path / "tests/data.txt").read_bytes().count(ending) == 2  # the bytes are really there
    got = run.texts(tmp_path, "tests", True, 0, 0, ["a"], 1)
    assert got == ["Hello World\nline2\n", 'def test_a():\n    S = """x\ny"""\n', "x\ny"]
    crlf_fp = run.fingerprint(_cfg(dir="tests", py_strings=True), tmp_path)
    for name, data in lf.items():
        (tmp_path / name).write_bytes(data)
    _fresh(monkeypatch)
    assert crlf_fp == run.fingerprint(_cfg(dir="tests", py_strings=True), tmp_path)


def test_each_key_hashes_the_function_output_over_the_corpus(tmp_path, monkeypatch):
    _fresh(monkeypatch)
    _tree(tmp_path)
    out = run.fingerprint(_cfg(dir="tests"), tmp_path)
    texts = run.texts(tmp_path, "tests", False, 0, 0, ["a"], 40)
    want = hashlib.sha256()
    for t in texts:
        want.update(repr((t.upper(), len(t))).encode())
    assert out["up"] == want.hexdigest() and set(out) == {"up", "low"} and out["up"] != out["low"]


def test_fields_hash_attributes_of_the_result_not_its_repr(tmp_path, monkeypatch):
    _fresh(monkeypatch)
    _tree(tmp_path, {**TREE, "src/lib/engine.py": (
        "from types import SimpleNamespace as R\n\n\n"
        "def scan(text, arg):\n    return R(code=text.lower(), noise=object())\n")})
    a = run.fingerprint(_cfg(fields=["code"]), tmp_path)
    assert a == run.fingerprint(_cfg(fields=["code"]), tmp_path)  # the repr of `noise` would differ


def test_a_key_is_an_argument_and_keys_from_adds_the_keys_of_a_mapping_when_it_exists(tmp_path, monkeypatch):
    _fresh(monkeypatch)
    _tree(tmp_path, {**TREE, "src/lib/engine.py": LIB + "TABLE = {'up': 1, 'extra': 2}\n"})
    out = run.fingerprint(_cfg(keys=["plain="], keys_from=["lib.engine:TABLE", "lib.engine:NOPE"]), tmp_path)
    assert set(out) == {"plain", "up", "extra"}  # a missing attribute adds none
    assert run.keys_of(_cfg(keys=["plain="]))["plain"] == ""
    assert run.keys_of(_cfg(keys=["k"]))["k"] == "k"


def test_a_change_to_one_keys_output_changes_only_its_hash(tmp_path, monkeypatch):
    _fresh(monkeypatch)
    _tree(tmp_path)
    before = run.fingerprint(_cfg(), tmp_path)
    _tree(tmp_path, {"src/lib/engine.py": LIB.replace("text.lower()", "text.lower() + '!'")})
    _fresh(monkeypatch)
    after = run.fingerprint(_cfg(), tmp_path)
    assert after["up"] == before["up"] and after["low"] != before["low"]


def _command(tmp_path, *extra):
    return ["rco", "fingerprint", "--path", "src", "--call", "lib.engine:scan", "--dir", "tests",
            "--generate", "20", "--seed", "3", "--pieces-json", '["a", "B"]', *extra]


def test_the_command_prints_the_object_rco_tests_reads_and_runs_in_a_fresh_process(tmp_path, monkeypatch, capfd):
    _tree(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert cli.main(_command(tmp_path, "--key", "up", "--key", "low=")[1:]) == 0
    out = json.loads(capfd.readouterr().out)
    assert set(out) == {"up", "low"} and all(len(v) == 64 for v in out.values())
    assert "lib" not in sys.modules  # the measured code was imported by the helper, not here


def test_a_command_starting_with_rco_runs_this_rco_on_a_copy_of_the_tree(tmp_path):
    repo, sha = fixture.make_repo(tmp_path / "r", TREE)
    got = fingerprint.hashes(repo, sha, _command(tmp_path, "--key", "up"))
    assert got is not None and set(got) == {"up"}
    assert got == fingerprint.hashes(repo, sha, _command(tmp_path, "--key", "up"))


def test_usage_errors_and_a_failing_function_are_not_a_hash(tmp_path, monkeypatch, capsys):
    _tree(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["fingerprint", "--call", "nocolon", "--key", "k"]) == 2
    assert cli.main(["fingerprint", "--call", "lib.engine:scan"]) == 2
    capsys.readouterr()
    repo, sha = fixture.make_repo(tmp_path / "r", {**TREE, "src/lib/engine.py": "def scan(t, a):\n    raise ValueError(t)\n"})
    assert fingerprint.hashes(repo, sha, _command(tmp_path, "--key", "up")) is None


def test_rco_tests_narrows_by_an_rco_fingerprint_entry(tmp_path):
    files = {**TREE, "tests/test_engine.py": "from lib.engine import scan\n\n\ndef test_e():\n    assert scan('a', 'x')\n",
             "tests/test_up.py": "from lib.engine import scan\n\n\ndef test_up():\n    assert scan('a', 'up')\n"}
    repo, s1 = fixture.make_repo(tmp_path / "r", files)
    s2 = fixture.commit(repo, {"src/lib/engine.py": LIB.replace("text.lower()", "str.lower(text)")})
    fp = Fingerprint(("src/lib/engine.py",), tuple(_command(tmp_path, "--key", "up", "--key", "low")),
                     ("tests/test_engine.py",))
    plain = affected(repo, s1, s2)
    got = affected(repo, s1, s2, fingerprints=(fp,))
    assert {"tests/test_engine.py", "tests/test_up.py"} <= set(plain.tests)
    assert set(got.tests) == {"tests/test_engine.py"} and got.fingerprint.changed == ()


def test_source_strings_extracts_literals_across_languages_and_py_strings_alias(tmp_path, monkeypatch, capfd):
    files = {
        **TREE,
        "tests/sample.ts": '// don\'t trip on apostrophe\nexport const msg = "ts literal";\nconst tpl = `backtick text`;\n',
        "tests/sample.go": 'package sample\n/* block comment "ignored" */\nvar s = "go literal"\nvar raw = `go raw string`\n',
        "tests/sample.rs": 'pub fn greet() -> &\'static str { "rust literal" }\n',
    }
    _tree(tmp_path, files)
    got = run.texts(tmp_path, "tests", True, 0, 0, ["a"], 1)
    assert "quoted string" in got
    assert "ts literal" in got
    assert "backtick text" in got
    assert "go literal" in got
    assert "go raw string" in got
    assert "rust literal" in got
    assert "ignored" not in got

    monkeypatch.chdir(tmp_path)
    assert cli.main(_command(tmp_path, "--key", "up", "--source-strings")[1:]) == 0
    out_new = json.loads(capfd.readouterr().out)
    assert cli.main(_command(tmp_path, "--key", "up", "--py-strings")[1:]) == 0
    out_alias = json.loads(capfd.readouterr().out)
    assert out_new == out_alias
