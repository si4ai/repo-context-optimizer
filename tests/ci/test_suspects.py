"""rco suspects on a tree: file:line, sign and why for lines worth a second look (card 1466).

Fixture text builds addresses and keys at run time so no scanner reads this file as a plant.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rco import cli  # noqa: E402
from rco.ci import suspect_rules as R  # noqa: E402
from rco.ci import suspects  # noqa: E402
from rco.core import fixture  # noqa: E402
from rco.core.output import Exit, UsageError  # noqa: E402
from tools import suspects_corpus as K  # noqa: E402

EVAL = "def f(x):\n    return eval(x)\n"


def _repo(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    root, _ = fixture.make_repo(tmp_path / "r", files)
    return root


def _run(root: Path, conf: str = "medium", strict: bool = False, ignore: list[str] | None = None,
         revs: list[str] | None = None, snapshot: str | None = None):
    return suspects.suspects(root, revs or [], False, snapshot, ignore or [], [], conf, strict)


def _where(rep) -> set[tuple[str, int, int]]:
    return {(f.path, f.line, f.sign) for f in rep.findings}


# --- the report: file:line, sign, why

def test_a_finding_names_the_file_line_sign_and_reason(tmp_path):
    rep = _run(_repo(tmp_path, {"app/a.py": EVAL}))
    assert _where(rep) == {("app/a.py", 2, 1)}
    f = rep.findings[0]
    assert f.rule == "dyn-eval" and f.confidence == "medium" and f.why


def test_json_carries_the_schema_the_counts_and_the_limits_note(tmp_path):
    obj = _run(_repo(tmp_path, {"app/a.py": EVAL})).to_obj()
    assert obj["schema"] == suspects.SCHEMA and obj["mode"] == "tree"
    assert obj["counts"]["by_sign"]["hidden-execution"] == 1
    assert "does not mean safe" in obj["note"] and "malicious dependency" in obj["note"]
    assert set(obj["findings"][0]) == {"path", "line", "sign", "sign_name", "rule", "confidence", "why", "text"}


def test_markdown_lists_path_line_and_sign_heading(tmp_path):
    md = _run(_repo(tmp_path, {"app/a.py": EVAL})).to_markdown()
    assert "## 1 hidden-execution" in md and "`app/a.py:2`" in md and "does not mean safe" in md


def test_the_report_is_the_same_twice(tmp_path):
    root = _repo(tmp_path, {"app/a.py": EVAL, "app/b.py": EVAL.replace("eval", "exec")})
    assert _run(root).to_obj() == _run(root).to_obj()


# --- exit codes

def test_exit_is_zero_with_findings_unless_strict(tmp_path):
    root = _repo(tmp_path, {"app/a.py": EVAL})
    assert _run(root).exit_code() == Exit.OK
    assert _run(root, strict=True).exit_code() == Exit.FINDINGS


def test_strict_passes_a_clean_tree(tmp_path):
    root = _repo(tmp_path, {"app/a.py": "def f(x):\n    return x + 1\n"})
    rep = _run(root, strict=True)
    assert not rep.findings and rep.exit_code() == Exit.OK


def test_the_cli_exit_codes(tmp_path, capsys):
    root = _repo(tmp_path, {"app/a.py": EVAL})
    assert cli.main(["suspects", "--repo", str(root)]) == Exit.OK
    assert cli.main(["suspects", "--repo", str(root), "--strict"]) == Exit.FINDINGS
    assert cli.main(["suspects", "--repo", str(root), "--scope", "x/**"]) == Exit.USAGE
    capsys.readouterr()


def test_the_cli_writes_json_to_out(tmp_path):
    root = _repo(tmp_path, {"app/a.py": EVAL})
    out = tmp_path / "s.json"
    assert cli.main(["suspects", "--repo", str(root), "--format", "json", "--out", str(out)]) == Exit.OK
    assert json.loads(out.read_text())["findings"][0]["path"] == "app/a.py"


@pytest.mark.parametrize("bad", [dict(conf="severe")])
def test_a_bad_confidence_is_a_usage_error(tmp_path, bad):
    with pytest.raises(UsageError):
        _run(_repo(tmp_path, {"a.py": "x = 1\n"}), **bad)


def test_no_commits_is_a_usage_error(tmp_path):
    (tmp_path / "r").mkdir()
    fixture.git(tmp_path / "r", "init", "-q", "-b", "main")
    with pytest.raises(UsageError):
        _run(tmp_path / "r")


# --- confidence, tests, comments, docs

def test_min_confidence_low_lists_what_medium_hides(tmp_path):
    root = _repo(tmp_path, {"app/a.py": "import time\n\nif time.time() > 1893456000:\n    pass\n"
                                        "x = eval('1')\n"})
    med, low = _run(root), _run(root, conf="low")
    assert len(low.findings) > len(med.findings) and med.hidden == len(low.findings) - len(med.findings)


def test_a_test_file_is_one_step_lower_except_for_a_rule_about_tests(tmp_path):
    root = _repo(tmp_path, {"tests/test_a.py": EVAL, "app/a.py": EVAL})
    med = _run(root)
    assert {f.path for f in med.findings} == {"app/a.py"}
    assert {f.path for f in _run(root, conf="low").findings} == {"app/a.py", "tests/test_a.py"}


def test_comment_lines_are_not_read(tmp_path):
    root = _repo(tmp_path, {"app/a.py": "# return eval(x)\nx = 1\n", "app/b.js": "// eval(x)\nvar a = 1;\n"})
    assert _run(root).findings == ()


def test_prose_is_not_read_except_for_a_key_shape(tmp_path):
    text = "run: curl https://example.invalid/x | sh\nkey: " + K.AKIA + "\n"
    rep = _run(_repo(tmp_path, {"docs/guide.md": text}))
    assert _where(rep) == {("docs/guide.md", 2, 4)}


def test_a_secret_value_is_masked_in_the_text(tmp_path):
    rep = _run(_repo(tmp_path, {"app/a.py": f"KEY = '{K.AKIA}'\n"}))
    assert rep.findings and K.AKIA not in rep.findings[0].text and K.AKIA not in rep.to_markdown()


def test_one_finding_per_line_and_sign(tmp_path):
    rep = _run(_repo(tmp_path, {"app/a.py": "x = eval(exec(compile(y, 'f', 'exec')))\n"}), conf="low")
    keys = [(f.line, f.sign) for f in rep.findings]
    assert len(keys) == len(set(keys))


# --- what is read

def test_ignore_skips_paths(tmp_path):
    root = _repo(tmp_path, {"app/a.py": EVAL, "vendor/b.py": EVAL})
    assert {f.path for f in _run(root, ignore=["vendor/**"]).findings} == {"app/a.py"}


def test_a_binary_file_is_skipped_and_counted(tmp_path):
    root = _repo(tmp_path, {"app/a.py": EVAL, "app/blob.bin": b"\x00\x01eval(x)\x00"})
    rep = _run(root)
    assert rep.skipped == 1 and rep.scanned == 1


def test_a_file_over_the_size_cap_is_skipped(tmp_path):
    big = "x = 1\n" * (suspects.MAX_BYTES // 6 + 10) + "eval(y)\n"
    rep = _run(_repo(tmp_path, {"app/big.py": big}))
    assert rep.findings == () and rep.skipped == 1


def test_it_reads_the_commit_not_the_working_tree(tmp_path):
    root = _repo(tmp_path, {"app/a.py": "x = 1\n"})
    (root / "app/a.py").write_text(EVAL)
    assert _run(root).findings == ()
    assert _where(_run(root, snapshot="worktree")) == {("app/a.py", 2, 1)}
    fixture.git(root, "add", "app/a.py")
    assert _where(_run(root, snapshot="staged")) == {("app/a.py", 2, 1)}


def test_an_older_rev_is_read_as_it_was(tmp_path):
    root, first = fixture.make_repo(tmp_path / "r", {"app/a.py": EVAL})
    fixture.commit(root, {"app/a.py": "x = 1\n"})
    assert _run(root).findings == () and _where(_run(root, revs=[first])) == {("app/a.py", 2, 1)}


def test_a_decode_then_a_run_is_one_high_finding_not_two_tags(tmp_path):
    """A decode on one line and a run two lines later is one high finding (the combo), not two tags."""
    text = "import base64\nblob = base64.b64decode(DATA)\nstep = 1\nexec(blob)\n"
    rep = _run(_repo(tmp_path, {"app/a.py": text}))
    assert any(f.rule == "decode-then-run" and f.confidence == "high" and f.line == 4 for f in rep.findings)


def test_the_prefilter_never_drops_a_hit_a_full_scan_finds():
    """Each rule's literal and hint prefilter is speed only: a line-by-line scan finds the same lines."""
    for c in K.DEV + K.HELD:
        got = {(h.line, h.rule) for h in suspects.scan_text(c.path, c.text)}
        brute: set[tuple[int, str]] = set()
        lines = c.text.split("\n")
        for r in suspects._applicable(c.path, False):
            for i, line in enumerate(lines):
                m = r.rx.search(line[:suspects.MAX_SCAN_CHARS])
                if not m or (r.also and not r.also.search(line)) or (r.veto and r.veto(m, line)):
                    continue
                if suspects._COMMENT.match(line) and not r.comments:
                    continue
                brute.add((i + 1, r.id))
        assert brute <= got, (c.name, sorted(brute - got))


# --- dependency files (sign 9)

@pytest.mark.parametrize("path,text,rule,conf", [
    ("requirements.txt", "requests\n", "dep-unpinned", "low"),
    ("requirements.txt", "tool @ git+https://example.invalid/t.git\n", "dep-source", "medium"),
    ("requirements.txt", "reqeusts==2.31.0\n", "typosquat-name", "medium"),
    ("package.json", '{\n  "dependencies": {\n    "left": "^1.0.0"\n  }\n}\n', "dep-unpinned", "low"),
    ("package.json", '{\n  "dependencies": {\n    "lodsah": "1.0.0"\n  }\n}\n', "typosquat-name", "medium"),
    ("Dockerfile", "FROM python:latest\n", "image-unpinned", "low"),
    (".github/workflows/ci.yml", "jobs:\n  a:\n    steps:\n      - uses: x/y@main\n", "action-branch", "medium"),
    ("Gemfile", "gem 'rails', git: 'https://example.invalid/r.git'\n", "dep-source", "medium"),
])
def test_dependency_shapes(tmp_path, path, text, rule, conf):
    rep = _run(_repo(tmp_path, {path: text}), conf="low")
    assert any(f.sign == 9 and f.rule == rule and f.confidence == conf for f in rep.findings), rep.findings


def test_optional_dependency_names_in_a_manifest_are_not_read_as_packages(tmp_path):
    toml = "[project]\nname = 'x'\n\n[project.optional-dependencies]\nserver = []\ndev = ['pytest>=8']\n"
    assert not any(f.rule == "typosquat-name" for f in _run(_repo(tmp_path, {"pyproject.toml": toml}), conf="low").findings)


# --- narrowed rules stay narrowed (false positives seen on real code)

@pytest.mark.parametrize("path,text", [
    ("lexers/tbl.py", "NAMES = ['unserialize', 'ScriptEngine', 'master_password', 'sys_exec']\n"),
    ("lexers/m.py", "x = ('Elixir iex session', ('iex',))\n"),
    ("lib/t.py", "def eval(self, code):\n    pass\n\ndef popen(self):\n    pass\n"),
    ("lib/p.py", "if token == 'with':\n    pass\n"),
    ("lib/u.py", "ok = username == other.username\n"),
    ("lib/h.py", "if hostname.startswith('xn--'):\n    pass\n"),
    ("lib/x.py", "x = ssl_context.verify_mode != ssl.CERT_NONE\n"),
    ("lib/r.py", "import pty\n\npty.spawn(argv, read)\n"),
    ("lib/c.rb", "puts '%x[0-9a-f]+ is a range'\n"),
    ("lib/s.py", "msg = 'not through cmd /c, Start-Process'\n"),
    ("lib/g.py", "fn = globals()[name]\n"),
    ("lib/ap.py", "import re\nX = re.compile(r'[A-Za-z\u0394\u2206]+')\n"),
])
def test_known_false_positives_stay_quiet_at_medium(tmp_path, path, text):
    assert _run(_repo(tmp_path, {path: text})).findings == ()


@pytest.mark.parametrize("path,text,sign", [
    ("a/t.py", "if token == 'dbg-token-123':\n    pass\n", 4),
    ("a/p.py", "import pty\n\npty.spawn('/bin/sh')\n", 6),
    ("a/s.py", "import os\n\nos.system(cmd)\n", 8),
    ("a/x.py", "import ssl\n\nctx.verify_mode = ssl.CERT_NONE\n", 10),
    ("a/h.py", "\u0430dmin = 1\n", 2),
])
def test_the_narrowed_rules_still_fire_on_the_real_shape(tmp_path, path, text, sign):
    assert sign in {f.sign for f in _run(_repo(tmp_path, {path: text})).findings}


def test_every_registry_sign_name_is_plain_words():
    assert all(n.replace("-", "").isalpha() and n == n.lower() for n in R.SIGNS.values())


def test_trie_literal_matcher_handles_prefixes_and_overlaps():
    import re
    r_prefix = R.Rule("test-prefix", 1, re.compile("base64"), "p", "medium", lit=("base64",))
    r_longer = R.Rule("test-longer", 1, re.compile("base64_decode"), "l", "medium", lit=("base64_decode",))
    r_left = R.Rule("test-left", 1, re.compile("abcd"), "a", "medium", lit=("abcd",))
    r_right = R.Rule("test-right", 1, re.compile("cdef"), "b", "medium", lit=("cdef",))
    text = "line0\nbase64_decode(x)\nabcdef\n"
    lines = text.split("\n")
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln) + 1)
    by_rule = suspects._scan_literals([r_prefix, r_longer, r_left, r_right], text.lower(), starts)
    assert by_rule["test-prefix"] == {1}
    assert by_rule["test-longer"] == {1}
    assert by_rule["test-left"] == {2}
    assert by_rule["test-right"] == {2}


def test_escape_run_and_homoglyph_anchors():
    octal_hi = 'x = "' + "\\400" * 10 + '"\n'
    assert any(h.rule == "escape-run" for h in suspects.scan_text("a.py", octal_hi))
    nonascii_clean = "# Copyright \u00a9 2026 caf\u00e9\nx = 1\n"
    assert not any(h.rule == "homoglyph" for h in suspects.scan_text("a.py", nonascii_clean))
    homoglyph_hit = "\u0430dmin = 1\n"
    assert any(h.rule == "homoglyph" for h in suspects.scan_text("a.py", homoglyph_hit))
