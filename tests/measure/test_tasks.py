"""Card 1418: `rco baseline --tasks` prints tokens to finish five fixed tasks, labeled modeled."""
import json
import re

import pytest

from rco import cli
from rco.core import fixture
from rco.core.output import Exit
from rco.measure import baseline, metrics, tasks

CORE = ("def compute_total(x: int, y: int) -> int:\n"
        "    return x + y\n")
CORE2 = ("def compute_total(x: int, y: int) -> int:\n"
         "    return x + y + 1\n\n\n"
         "def compute_extra(x: int) -> int:\n"
         "    return x * 2\n")
TEST = "from pkg.core import compute_total\n\n\ndef test_it():\n    assert compute_total(1, 2) == 3\n"
TEST2 = TEST + "\n\ndef test_extra():\n    assert True\n"


def _fake_tags(repo, rev, paths):
    """ctags -x stand-in: one tag per `def NAME` line, so the test needs no ctags binary."""
    out, tags = [], []
    for p in paths:
        text = tasks._blob(repo, rev, p)
        for n, line in enumerate((text or "").splitlines(), 1):
            m = re.match(r"(\s*)def (\w+)", line)
            if m:
                tags.append(tasks.Tag(m.group(2), "function", n, p, line.strip(), len(m.group(1))))
                out.append(f"{m.group(2)} function {n} {p} {line.strip()}")
    return "\n".join(out) + "\n", tags


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "_tags", _fake_tags)
    monkeypatch.setattr(baseline, "_ctags_bin", lambda: "ctags")
    repo, a = fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "", "pkg/core.py": CORE, "tests/test_core.py": TEST,
    })
    fixture.commit(repo, {"pkg/core.py": CORE2, "tests/test_core.py": TEST2}, "edit core and test")
    return repo


def test_tasks_json_is_modeled_and_t1_is_pinned_end_to_end(repo):
    name, count = metrics.counter()
    obj = tasks.tasks(repo, 50, count, name).to_obj()
    assert obj["schema"] == "rco.baseline.tasks/1" == tasks.SCHEMA
    assert obj["modeled"] is True and obj["tokenizer"]
    assert any(tasks.MODELED == a for a in obj["assumptions"])
    assert [t["id"] for t in obj["tasks"]] == ["T1", "T2", "T3", "T4", "T5"]
    t1 = obj["tasks"][0]
    assert t1["truth"]["answer"] == {"path": "pkg/core.py", "line": 1}
    assert t1["subject"]["symbol"] == "compute_total"
    rco_row, grep_row = t1["rows"]
    assert rco_row["side"] == "rco" and grep_row["side"] == "grep"
    assert rco_row["correct"] and grep_row["correct"]
    follow = "def compute_total(x: int, y: int) -> int:\n    return x + y + 1"
    assert rco_row["follow_up"] == grep_row["follow_up"] == count(follow)
    # rco is charged only the fields it reads; grep is charged its whole stdout
    assert rco_row["task_cost"] == rco_row["used"] + rco_row["follow_up"] < rco_row["printed"] + rco_row["follow_up"]
    assert grep_row["task_cost"] == grep_row["printed"] + grep_row["follow_up"]
    assert rco_row["density"] == round(rco_row["used"] / rco_row["task_cost"], 2)


def test_t2_t4_are_checked_against_truth_and_pair_tasks_skip_without_merges(repo):
    name, count = metrics.counter()
    by = {t["id"]: t for t in tasks.tasks(repo, 50, count, name).to_obj()["tasks"]}
    assert by["T2"]["truth"]["answer"] == ["tests/test_core.py"]
    assert all(r["correct"] for r in by["T2"]["rows"])
    assert by["T4"]["truth"]["answer"] == ["pkg/core.py:compute_extra"]
    assert by["T4"]["rows"][0]["side"] == "rco" and by["T4"]["rows"][0]["correct"]
    for tid in ("T3", "T5"):
        assert "no two diverged" in by[tid]["skipped"] and "rows" not in by[tid]


def test_cli_tasks_markdown_says_modeled_and_leaves_the_commit_report_alone(repo, capsys):
    assert cli.main(["baseline", "--repo", str(repo), "--tasks", "--format", "markdown"]) == Exit.OK
    md = capsys.readouterr().out
    assert "modeled, not a live agent run" in md and "| T1 " in md and "skipped:" in md
    assert cli.main(["baseline", "--repo", str(repo), "--last", "1"]) == Exit.OK
    assert json.loads(capsys.readouterr().out)["schema"] == baseline.SCHEMA


def test_tasks_refuses_the_commit_report_flags(repo, capsys):
    for extra in (["--grep"], ["--pr", "3"], ["--last", "2"], ["--since", "2026-01-01"]):
        assert cli.main(["baseline", "--repo", str(repo), "--tasks", *extra]) == Exit.USAGE
        assert "--tasks takes only --max-files" in capsys.readouterr().err
