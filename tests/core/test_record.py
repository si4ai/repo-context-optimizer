"""The rco: record line each of map, tests and merge-check prints on stderr."""
from __future__ import annotations

import json
import re

from rco import cli
from rco.ci import plan
from rco.core import fixture, record
from rco.core.canon import canonical_json
from rco.core.forest_model import estimate_tokens
from rco.core.output import Exit

MAP_RE = re.compile(r"^rco: map (\S+) tok vs (\S+) \((\d+) files\)$")
TESTS_RE = re.compile(r"^rco: tests (\d+)/(\d+)$")
TESTS_ALL_RE = re.compile(r"^rco: tests run_all (\d+)/(\d+) \((.+)\)$")
MC_RE = re.compile(r"^rco: merge-check (\d+) overlaps?$")


def test_fmt_tokens():
    assert record.fmt_tokens(0) == "0"
    assert record.fmt_tokens(999) == "999"
    assert record.fmt_tokens(1000) == "1k"
    assert record.fmt_tokens(4100) == "4.1k"
    assert record.fmt_tokens(38000) == "38k"
    assert record.fmt_tokens(28141) == "28.1k"


def test_segment_shapes():
    assert record.map_segment(4100, 38000, 12) == "map 4.1k tok vs 38k (12 files)"
    assert record.tests_segment(14, 212) == "tests 14/212"
    assert record.tests_segment(0, 212) == "tests 0/212"
    assert record.tests_segment(212, 212, run_all=True,
                                reason=".github/workflows/ci.yml: test config or infra, so every test may see it") == (
        "tests run_all 212/212 "
        "(.github/workflows/ci.yml: test config or infra, so every test may see it)")
    assert record.tests_segment(3, 3, run_all=True) == "tests run_all 3/3"
    assert record.merge_check_segment(0) == "merge-check 0 overlaps"
    assert record.merge_check_segment(1) == "merge-check 1 overlap"
    assert record.overlap_paths((), ("CHANGELOG.md",), ("CHANGELOG.md", "a.py")) == 2


def _line(err: str, prefix: str) -> str:
    lines = [ln for ln in err.splitlines() if ln.startswith(prefix)]
    assert lines, err
    return lines[-1]


def test_map_prints_parts_vs_for_files_even_with_rco_dir(tmp_path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "",
        "pkg/a.py": "X = 1\n",
        "pkg/b.py": "from pkg.a import X\n",
    })
    (repo / ".rco").mkdir()
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "pkg/b.py"]) == Exit.OK
    cap = capsys.readouterr()
    obj = json.loads(cap.out)
    line = _line(cap.err, "rco: map ")
    assert MAP_RE.match(line), line
    parts_tok = estimate_tokens(canonical_json(obj["parts"]).decode("utf-8"))
    file_tok = estimate_tokens((repo / "pkg/b.py").read_text())
    assert line == f"rco: {record.map_segment(parts_tok, file_tok, 1)}"
    ev = json.loads((repo / ".rco" / "events.jsonl").read_text().splitlines()[-1])
    assert ev["cmd"] == "map" and "map_tokens" in ev


def test_map_prints_without_rco_dir_and_writes_nothing(tmp_path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "r", {"a.py": "print(1)\n"})
    assert not (repo / ".rco").exists()
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "a.py"]) == Exit.OK
    cap = capsys.readouterr()
    line = _line(cap.err, "rco: map ")
    assert MAP_RE.match(line), line
    assert "map tokens=" not in cap.err
    assert not (repo / ".rco").exists()
    assert not list(repo.rglob("events.jsonl"))


def test_map_without_for_is_zero_files(tmp_path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "r", {"a.py": "print(1)\n"})
    assert cli.main(["map", "--repo", str(repo)]) == Exit.OK
    line = _line(capsys.readouterr().err, "rco: map ")
    assert line == "rco: map 0 tok vs 0 (0 files)"


def test_tests_line_select_and_all_tests_in_json(tmp_path, capsys):
    repo, s1 = fixture.make_repo(tmp_path / "r", {
        "src/app/__init__.py": "",
        "src/app/core.py": "def f():\n    return 1\n",
        "src/app/cli.py": "from app.core import f\n",
        "tests/helper.py": "from app import cli\n",
        "tests/test_cli.py": "from app.cli import f\n\n\ndef test_f():\n    assert f()\n",
        "tests/test_other.py": "import os\n",
    })
    s2 = fixture.commit(repo, {"src/app/core.py": "def f():\n    return 2\n"})
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    cap = capsys.readouterr()
    obj = json.loads(cap.out)
    assert obj["all_tests"] == ["tests/test_cli.py", "tests/test_other.py"]
    assert obj["select"] == "tests" and obj["tests"] == ["tests/test_cli.py"]
    line = _line(cap.err, "rco: tests ")
    assert line == "rco: tests 1/2"
    assert TESTS_RE.match(line)


def test_tests_run_all_line_uses_suite_size_and_first_reason(tmp_path, capsys):
    repo, s1 = fixture.make_repo(tmp_path / "r", {
        "src/app/__init__.py": "",
        "src/app/core.py": "def f():\n    return 1\n",
        "tests/test_cli.py": "from app.core import f\n",
        "tests/test_other.py": "import os\n",
    })
    s2 = fixture.commit(repo, {"data.csv": "y\n"})
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    cap = capsys.readouterr()
    obj = json.loads(cap.out)
    assert obj["run_all"] is True and obj["select"] == "all"
    assert obj["all_tests"] == ["tests/test_cli.py", "tests/test_other.py"]
    line = _line(cap.err, "rco: tests ")
    m = TESTS_ALL_RE.match(line)
    assert m, line
    assert m.group(1) == m.group(2) == "2"
    assert obj["reasons"] and m.group(3) == obj["reasons"][0]
    # the progress line must not label the graph selection as "tests"
    progress = [ln for ln in cap.err.splitlines() if ln.startswith("rco tests:")]
    assert progress and "run all" in progress[-1]
    assert "0 tests" not in progress[-1] or "2 tests" in progress[-1]


def test_tests_none_is_zero_over_suite(tmp_path, capsys):
    repo, s1 = fixture.make_repo(tmp_path / "r", {
        "README.md": "x\n",
        "tests/test_other.py": "import os\n",
    })
    s2 = fixture.commit(repo, {"README.md": "y\n"})
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    cap = capsys.readouterr()
    obj = json.loads(cap.out)
    assert obj["select"] == "none" and obj["all_tests"] == ["tests/test_other.py"]
    assert _line(cap.err, "rco: tests ") == "rco: tests 0/1"


def test_merge_check_default_zero_overlaps(tmp_path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n"})
    fixture.git(repo, "switch", "-q", "-c", "other")
    fixture.commit(repo, {"b.py": "y = 2\n"})
    fixture.git(repo, "switch", "-q", "main")
    assert cli.main(["merge-check", "other", "--onto", "main", "--repo", str(repo)]) in (0, 1)
    line = _line(capsys.readouterr().err, "rco: merge-check ")
    assert line == "rco: merge-check 0 overlaps"
    assert MC_RE.match(line)


def test_merge_check_order_counts_overlap_paths_not_findings(tmp_path, capsys):
    """A stacked pair with an empty overlap list is 0; a shared file is 1."""
    # two branches that both edit the same file vs one stacked with no overlap
    repo, base = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n", "b.py": "y = 1\n"})
    fixture.git(repo, "switch", "-q", "-c", "left", base)
    fixture.commit(repo, {"shared.py": "s = 1\n"})
    fixture.git(repo, "switch", "-q", "-c", "right", base)
    fixture.commit(repo, {"shared.py": "s = 2\n"})
    fixture.git(repo, "switch", "-q", "main")
    rc = cli.main(["merge-check", "--order", "left", "right", "--onto", "main",
                   "--repo", str(repo)])
    cap = capsys.readouterr()
    line = _line(cap.err, "rco: merge-check ")
    assert line == "rco: merge-check 1 overlap", (line, cap.err)
    assert rc in (0, 1)
    p = plan.plan(repo, ["left", "right"], onto="main")
    assert record.overlap_paths(*(pair.overlap for pair in p.pairs)) == 1


def test_merge_check_stacked_empty_overlap_is_zero(tmp_path, capsys):
    """Stacked (contains) is not an overlap: a feature on the target shares no changed path."""
    repo, _ = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n"})
    fixture.git(repo, "switch", "-q", "-c", "feature")
    fixture.commit(repo, {"b.py": "y = 1\n"})
    fixture.git(repo, "switch", "-q", "main")
    cli.main(["merge-check", "--order", "main", "feature", "--onto", "main",
              "--repo", str(repo)])
    p = plan.plan(repo, ["main", "feature"], onto="main")
    stacked = [pair for pair in p.pairs if pair.contains and not pair.overlap]
    assert stacked, [(pair.contains, pair.overlap, pair.first, pair.then) for pair in p.pairs]
    n = record.overlap_paths(*(pair.overlap for pair in p.pairs))
    line = _line(capsys.readouterr().err, "rco: merge-check ")
    assert line == "rco: merge-check 0 overlaps"
    assert n == 0
