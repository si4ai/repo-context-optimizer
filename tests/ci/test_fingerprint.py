"""[[tests.fingerprint]]: a shared-code change runs only the tests whose output keys changed."""
import json
import sys

from rco import cli
from rco.ci.affected import affected
from rco.core.config import Fingerprint, parse
from rco.core.output import Exit
from rco.core import fixture

ENGINE = "def scan(text, lang):\n    return text.upper() if lang == 'go' else text.lower()\n"
# the repo's own fingerprint: one hash per key over its inputs
FP = ("import hashlib, json\nfrom app.engine import scan\n"
      "print(json.dumps({k: hashlib.sha256(scan('Ab', k).encode()).hexdigest() for k in ('go', 'kotlin')}))\n")
REPO = {
    "app/__init__.py": "",
    "app/engine.py": ENGINE,
    "fp.py": FP,
    "tests/test_engine.py": "from app.engine import scan\n\n\ndef test_scan():\n    assert scan('a', 'x')\n",
    "tests/test_go.py": "from app.engine import scan\n\n\ndef test_go():\n    assert scan('a', 'go') == 'A'\n",
    "tests/test_kotlin.py": "from app.engine import scan\n\n\ndef test_kt():\n    assert scan('A', 'kotlin') == 'a'\n",
    "tests/test_any.py": "from app.engine import scan\n\n\ndef test_any():\n    assert scan('a', 'zz')\n",
}
FPS = (Fingerprint(("app/engine.py",), (sys.executable, "fp.py"), ("tests/test_engine.py",)),)


def _files(r):
    return set(r.tests)


def test_a_refactor_with_no_output_change_runs_only_the_own_tests(tmp_path):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"app/engine.py": ENGINE.replace("text.lower()", "str.lower(text)")})
    assert _files(affected(repo, s1, s2)) == {"tests/test_engine.py", "tests/test_go.py",
                                              "tests/test_kotlin.py", "tests/test_any.py"}
    r = affected(repo, s1, s2, fingerprints=FPS)
    assert _files(r) == {"tests/test_engine.py"}
    assert r.fingerprint is not None and r.fingerprint.changed == ()


def test_an_output_change_keeps_its_key_and_the_keyless_tests(tmp_path):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"app/engine.py": ENGINE.replace("text.lower()", "text.lower() + '!'")})
    r = affected(repo, s1, s2, fingerprints=FPS)
    assert r.fingerprint.changed == ("kotlin",)
    assert _files(r) == {"tests/test_engine.py", "tests/test_kotlin.py", "tests/test_any.py"}


def test_a_failing_command_or_cautious_or_another_file_does_not_narrow(tmp_path):
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"app/engine.py": ENGINE.replace("text.lower()", "str.lower(text)")})
    every = {"tests/test_engine.py", "tests/test_go.py", "tests/test_kotlin.py", "tests/test_any.py"}
    bad = (Fingerprint(("app/engine.py",), (sys.executable, "-c", "print('no')"), ()),)
    assert _files(affected(repo, s1, s2, fingerprints=bad)) == every
    assert every <= _files(affected(repo, s1, s2, cautious=True, fingerprints=FPS))
    s3 = fixture.commit(repo, {"app/engine.py": ENGINE.replace("text.lower()", "str.lower(text)"),
                               "app/other.py": "X = 1\n"})
    assert affected(repo, s1, s3, fingerprints=FPS).fingerprint is None


def test_fingerprint_config_and_json(tmp_path, capsys):
    c = parse('[[tests.fingerprint]]\npaths = ["a.py"]\ncommand = ["python", "fp.py"]\n')
    assert c.tests_fingerprints == (Fingerprint(("a.py",), ("python", "fp.py"), ()),)
    repo, s1 = fixture.make_repo(tmp_path / "r", REPO)
    s2 = fixture.commit(repo, {"app/engine.py": ENGINE.replace("text.lower()", "str.lower(text)")})
    # rco.toml is read from the working tree, not from a commit
    (repo / "rco.toml").write_text('[[tests.fingerprint]]\npaths = ["app/engine.py"]\n'
                                   f"command = ['{sys.executable}', 'fp.py']\nown = [\"tests/test_engine.py\"]\n")
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    obj = json.loads(capsys.readouterr().out)
    assert obj["fingerprint"] == {"keys": ["go", "kotlin"], "changed": []}
    assert obj["tests"] == ["tests/test_engine.py"]


def test_entry_narrows_only_a_change_the_entry_alone_reaches(tmp_path):
    engine = ENGINE + "\n\ndef brace(text):\n    return text.find('{')\n"
    repo, s1 = fixture.make_repo(tmp_path / "r", {**REPO, "app/engine.py": engine})
    fps = (Fingerprint(("app/engine.py",), (sys.executable, "fp.py"), ("tests/test_engine.py",), ("scan",)),)
    s2 = fixture.commit(repo, {"app/engine.py": engine.replace("text.lower()", "str.lower(text)")})
    assert set(affected(repo, s1, s2, fingerprints=fps).tests) == {"tests/test_engine.py"}
    # brace is not what the command runs: its change is not covered by the hashes
    s3 = fixture.commit(repo, {"app/engine.py": engine.replace("find('{')", "find('}')")})
    assert affected(repo, s2, s3, fingerprints=fps).fingerprint is None
