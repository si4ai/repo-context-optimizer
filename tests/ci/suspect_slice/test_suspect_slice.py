"""symbol-level slices of the files rco suspects flags (RCO 0.3.3)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from rco import cli  # noqa: E402
from rco.ci import suspect_slice as SS  # noqa: E402
from rco.core import fixture  # noqa: E402

EVAL = "eval(x)"


def _py_big() -> str:
    out = ['"""Module doc."""', "import os", "from sys import argv", "", "LIMIT = 3", ""]
    for k in range(30):
        out += [f"def f{k}(a):", f"    b = a + {k}", "    return b", ""]
    out += ["def caller(a):", "    return f3(a)", ""]
    out += ["def unrelated(a):", "    return a * 99", ""]
    out += ["class K:", "    def m(self):", f"        return {EVAL}", "", "    def other(self):",
            "        return 'other-marker'", ""]
    out += ["def uses_m(k):", "    return k.m()", ""]
    return "\n".join(out) + "\n"


def _line(text: str, needle: str) -> int:
    return next(i + 1 for i, ln in enumerate(text.split("\n")) if needle in ln)


def _blocks(sl) -> list[str]:
    return [f"{p}:{s}-{e}" for p, s, e in sl.ranges]


def test_python_hit_slices_its_function_and_same_file_caller_not_unrelated_functions():
    t = _py_big()
    hit = _line(t, "b = a + 3")
    sl = SS.slice_texts({"app/a.py": t}, {"app/a.py": [hit]})
    f3 = _line(t, "def f3(")
    caller = _line(t, "def caller(")
    assert (f"app/a.py:{f3}-{f3 + 2}") in _blocks(sl)
    assert (f"app/a.py:{caller}-{caller + 1}") in _blocks(sl)
    assert "def f7(" not in sl.text and "unrelated-marker" not in sl.text and "a * 99" not in sl.text
    assert '"""Module doc."""' in sl.text and "import os" in sl.text  # the short leading header
    assert sl.lines < len(t.split("\n")) // 3


def test_python_method_hit_slices_the_method_and_its_caller_not_the_whole_class():
    t = _py_big()
    hit = _line(t, EVAL)
    sl = SS.slice_texts({"app/a.py": t}, {"app/a.py": [hit]})
    assert "def m(self):" in sl.text and "def uses_m(k):" in sl.text
    assert "other-marker" not in sl.text


def test_js_hit_slices_its_function_and_same_file_caller():
    js = 'import x from "y";\n' + "\n".join(
        f"function g{k}() {{\n  return {k};\n}}\n" for k in range(40)) + \
        "function caller() {\n  return g3();\n}\n"
    hit = _line(js, "return 3;")
    sl = SS.slice_texts({"web/a.js": js}, {"web/a.js": [hit]})
    assert "function g3()" in sl.text and "function caller()" in sl.text
    assert "function g9()" not in sl.text and "function g30()" not in sl.text
    g3 = _line(js, "function g3()")
    assert f"=== web/a.js:{g3}-{g3 + 2}" in sl.text


def test_overlapping_hit_windows_merge_without_repeating_lines():
    md = "\n".join(f"line {i}" for i in range(1, 301)) + "\n"
    sl = SS.slice_texts({"README.md": md}, {"README.md": [100, 110, 125]})
    assert sl.ranges == (("README.md", 80, 145),)
    assert sl.text.count("\nline 110\n") == 1
    assert sl.text.startswith("=== README.md:80-145\n")


def test_touching_ranges_merge():
    rs = SS.merge([SS.Span(1, 5), SS.Span(6, 8), SS.Span(10, 12)])
    assert [(r.start, r.end) for r in rs] == [(1, 8), (10, 12)]


def test_small_file_is_sent_whole():
    t = "import os\n\ndef f(x):\n    return eval(x)\n"
    sl = SS.slice_texts({"a.py": t}, {"a.py": [4]})
    assert sl.ranges == (("a.py", 1, 4),)


def test_unparsed_and_markdown_files_fall_back_to_windows():
    md = "\n".join(f"row {i}" for i in range(1, 201)) + "\n"
    sl = SS.slice_texts({"docs/x.md": md}, {"docs/x.md": [100]})
    assert sl.ranges == (("docs/x.md", 80, 120),)
    bad = "def broken(:\n" + "\n".join(f"x{i} = {i}" for i in range(200))
    sl = SS.slice_texts({"b.py": bad}, {"b.py": [150]})
    assert sl.ranges == (("b.py", 130, 170),)


def test_files_mode_sends_each_flagged_file_whole():
    t = _py_big()
    sl = SS.slice_texts({"app/a.py": t}, {"app/a.py": [20]}, mode="files")
    n = len(t.split("\n")) - 1
    assert sl.ranges == (("app/a.py", 1, n),)


def test_every_finding_line_is_in_the_symbol_slice():
    t = _py_big()
    hits = [_line(t, "b = a + 3"), _line(t, EVAL), _line(t, "LIMIT = 3")]
    sl = SS.slice_texts({"app/a.py": t}, {"app/a.py": hits})
    for h in hits:
        assert any(p == "app/a.py" and s <= h <= e for p, s, e in sl.ranges)


def test_the_slice_is_deterministic():
    t = _py_big()
    a = SS.slice_texts({"app/a.py": t}, {"app/a.py": [20, 40]})
    b = SS.slice_texts({"app/a.py": t}, {"app/a.py": [40, 20]})
    assert a == b


def _repo(tmp_path: Path) -> Path:
    root, _ = fixture.make_repo(tmp_path / "r", {"app/a.py": _py_big().replace("b = a + 3", f"b = {EVAL}"),
                                                 "README.md": "# hi\n"})
    return root


def test_default_cli_output_is_unchanged_and_slice_mode_adds_keys(tmp_path, capsys):
    root = _repo(tmp_path)
    assert cli.main(["suspects", "--repo", str(root), "--json"]) == 0
    base = json.loads(capsys.readouterr().out)
    assert "slice" not in base and "slice_mode" not in base and "slice_ranges" not in base
    assert cli.main(["suspects", "--repo", str(root), "--json", "--slice-mode", "symbols"]) == 0
    obj = json.loads(capsys.readouterr().out)
    assert {k: v for k, v in obj.items() if k not in ("slice", "slice_mode", "slice_ranges")} == base
    assert obj["slice_mode"] == "symbols" and obj["slice_ranges"]
    assert "=== app/a.py:" in obj["slice"] and "a * 99" not in obj["slice"]
    assert cli.main(["suspects", "--repo", str(root), "--json", "--slice-mode", "files"]) == 0
    files = json.loads(capsys.readouterr().out)
    assert files["slice_mode"] == "files" and "a * 99" in files["slice"]


def test_markdown_default_is_unchanged_and_slice_mode_appends_a_section(tmp_path, capsys):
    root = _repo(tmp_path)
    cli.main(["suspects", "--repo", str(root), "--format", "markdown"])
    base = capsys.readouterr().out
    assert "## slice" not in base
    cli.main(["suspects", "--repo", str(root), "--format", "markdown", "--slice-mode", "symbols"])
    md = capsys.readouterr().out
    assert md.startswith(base.rstrip("\n")) and "## slice (symbols)" in md


def test_a_bad_slice_mode_is_a_usage_error(tmp_path, capsys):
    root = _repo(tmp_path)
    assert cli.main(["suspects", "--repo", str(root), "--slice-mode", "lines"]) == 2


@pytest.mark.parametrize("mode", ["files", "symbols"])
def test_slice_mode_works_with_diff(tmp_path, capsys, mode):
    root = _repo(tmp_path)
    fixture.git(root, "switch", "-q", "-c", "topic")
    fixture.commit(root, {"app/b.py": _py_big().replace("b = a + 7", f"b = {EVAL}")})
    code = cli.main(["suspects", "--diff", "main", "topic", "--repo", str(root), "--json", "--slice-mode", mode])
    assert code == 0
    obj = json.loads(capsys.readouterr().out)
    assert obj["mode"] == "diff" and obj["slice_mode"] == mode


def test_js_arrow_function_and_class_method_are_symbols():
    js = "\n".join(
        ["const alpha = 1;", "", "const beta = () => {", f"  const y = {EVAL};", "  return y;", "};", "",
         "function gamma() {", "  return 2;", "}", "", "class Shape {", "  run() {", "    return 3;", "  }", "}"]
    ) + "\n"
    syms = {s.name: (s.kind, s.start, s.end) for s in SS.symbols_of("web/a.js", js)}
    assert syms["beta"] == ("function", _line(js, "const beta"), _line(js, "};"))
    assert syms["gamma"][0] == "function"
    assert syms["Shape"][0] == "class" and syms["run"][0] == "method"


def test_js_arrow_function_hit_slices_the_arrow_not_a_window():
    js = 'import x from "y";\n' + "\n".join(
        f"function g{k}() {{\n  return {k};\n}}\n" for k in range(40)) + \
        f"const beta = () => {{\n  const y = {EVAL};\n  return y;\n}};\n"
    hit = _line(js, EVAL)
    sl = SS.slice_texts({"web/a.js": js}, {"web/a.js": [hit]})
    beta = _line(js, "const beta")
    assert f"=== web/a.js:{beta}-{beta + 3}" in sl.text
