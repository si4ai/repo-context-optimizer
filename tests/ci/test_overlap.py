"""rco merge-check --planned (card 1229): a claim-time hint from planned file lists, no LLM."""
import json

import pytest

from rco import cli
from rco.ci import overlap
from rco.core import fixture
from rco.core.output import Exit, UsageError

BASE = {
    "pyproject.toml": '[project]\nname = "x"\n',
    "core/__init__.py": "",
    "core/io.py": "def load(path: str) -> str:\n    return path\n",
    "app/__init__.py": "",
    "app/main.py": "from core.io import load\n\n\ndef main() -> str:\n    return load('a')\n",
    "app/extra.py": "def side() -> int:\n    return 1\n",
    "tools/__init__.py": "",
    "tools/fmt.py": "def fmt(s: str) -> str:\n    return s\n",
    "tests/test_main.py": "from app.main import main\n\n\ndef test_main():\n    assert main() == 'a'\n",
    "docs/guide.md": "# guide\n",
}


def _repo(tmp_path):
    """Branches: core edits core/io.py; app app/extra.py; docs docs/guide.md; tools tools/fmt.py."""
    repo, base = fixture.make_repo(tmp_path / "r", BASE)
    for name, path in (("core", "core/io.py"), ("app", "app/extra.py"), ("docs", "docs/guide.md"), ("tools", "tools/fmt.py")):
        fixture.git(repo, "switch", "-q", "-c", name, base)
        fixture.commit(repo, {path: BASE[path] + "\n# more\n"})
    fixture.git(repo, "switch", "-q", "main")
    return repo


def _run(repo, capsys, *args, planned="app/main.py\n", stdin=None, fmt="json"):
    p = repo.parent / "planned.txt"
    p.write_text(planned, encoding="utf-8")
    code = cli.main(["merge-check", *args, "--planned", str(p), "--onto", "main",
                     "--repo", str(repo), "--format", fmt])
    out = capsys.readouterr()
    return code, (json.loads(out.out) if fmt == "json" and out.out else out.out), out.err


def _hit(obj, name):
    return next(h for h in obj["hits"] if h["name"] == name)


def test_parse_planned_plain_list_block_and_comments():
    assert overlap.parse_planned("b.py\n# note\n./a.py, `c/d.py`  # why\n\nb.py\n") == \
        ("a.py", "b.py", "c/d.py")
    card = "Some goal.\n\nPlanned files: a.py, b.py\n- c/d.py\n* e.py\n\nDone when: x.py is fine\n"
    assert overlap.parse_planned(card) == ("a.py", "b.py", "c/d.py", "e.py")
    assert overlap.parse_planned("planned_files:\n  x.py\n") == ("x.py",)


def test_resolve_globs_directories_new_files_and_misses():
    tree = ["src/a.py", "src/b/c.py", "docs/x.md"]
    files, notes = overlap.resolve(["src/", "docs/*.md", "src/b", "new/file.py", "gone/", "no*match"], tree)
    assert files == ("docs/x.md", "new/file.py", "src/a.py", "src/b/c.py")
    assert notes == ("`gone/` matches no file at the target", "`no*match` matches no file at the target")


def test_file_overlap_with_a_branch_and_a_card(tmp_path, capsys):
    repo = _repo(tmp_path)
    cards = tmp_path / "cards.json"
    cards.write_text(json.dumps({"schema": "rco.plans/1", "cards": [
        {"card": "7", "detail": "Planned files:\n- app/main.py\n- docs/guide.md\n"},
        {"card": "8", "files": ["tools/fmt.py"]}]}), encoding="utf-8")
    fixture.git(repo, "switch", "-q", "-c", "same", "main")
    fixture.commit(repo, {"app/main.py": BASE["app/main.py"] + "\n# x\n"})
    fixture.git(repo, "switch", "-q", "main")
    code, obj, _ = _run(repo, capsys, "same", "docs", "--card", "6", "--others", str(cards))
    assert code == Exit.OK                       # a hint never blocks
    assert obj["schema"] == "rco.merge-check.planned/1" and obj["card"] == "6"
    assert obj["compared"] == {"cards": 2, "branches": 2} and obj["flags"] == 2
    assert [(h["kind"], h["name"]) for h in obj["hits"]] == [("card", "7"), ("branch", "same")]
    assert _hit(obj, "7")["files"] == ["app/main.py"] and _hit(obj, "same")["files"] == ["app/main.py"]
    assert _hit(obj, "7")["modules"] == ["app"]


def test_forest_dependency_either_way_and_same_module(tmp_path, capsys):
    repo = _repo(tmp_path)
    _, obj, _ = _run(repo, capsys, "core", "app", "tools", "docs")
    core = _hit(obj, "core")
    assert core["files"] == [] and core["modules"] == []
    assert core["you_depend"] == [{"module": "app", "on": "core"}] and core["they_depend"] == []
    assert _hit(obj, "app")["modules"] == ["app"] and _hit(obj, "app")["files"] == []
    _, obj, _ = _run(repo, capsys, "app", planned="core/io.py\n")
    assert _hit(obj, "app")["they_depend"] == [{"module": "app", "on": "core"}]
    names = {h["name"] for h in obj["hits"]}
    assert "tools" not in names and "docs" not in names


def test_docs_tests_and_a_new_file_count_only_as_files(tmp_path, capsys):
    repo = _repo(tmp_path)
    planned = "docs/guide.md\ntests/test_main.py\napp/new.py\n"
    _, obj, _ = _run(repo, capsys, "docs", "tools", planned=planned)
    assert [h["name"] for h in obj["hits"]] == ["docs"] and obj["hits"][0]["files"] == ["docs/guide.md"]
    assert obj["modules"] == ["app"]             # the new file still has a module
    _, obj, _ = _run(repo, capsys, "core", planned=planned)   # so it depends on core like its siblings
    assert obj["hits"][0]["you_depend"] == [{"module": "app", "on": "core"}]


def test_no_overlap_and_markdown(tmp_path, capsys):
    repo = _repo(tmp_path)
    code, md, _ = _run(repo, capsys, "tools", planned="app/main.py\n", fmt="markdown")
    assert code == Exit.OK and "No overlap found." in md
    assert md.startswith("# rco merge-check --planned  (hint only: never blocks a claim")
    assert "## Cannot prove" in md
    _, md, _ = _run(repo, capsys, "core", "app", fmt="markdown")
    assert "## branch core" in md and "- your `app` depends on `core`, which they touch" in md
    assert "- same module: `app`" in md


def test_same_input_same_bytes(tmp_path, capsys):
    repo = _repo(tmp_path)
    first = _run(repo, capsys, "core", "app")[1]
    assert _run(repo, capsys, "app", "core")[1] == first   # branch order does not matter


def test_usage_errors(tmp_path, capsys):
    repo = _repo(tmp_path)
    p = tmp_path / "p.txt"
    p.write_text("app/main.py\n", encoding="utf-8")
    base = ["merge-check", "core", "--onto", "main", "--repo", str(repo)]
    assert cli.main([*base, "--card", "1"]) == Exit.USAGE
    assert "--card and --others need --planned" in capsys.readouterr().err
    assert cli.main([*base, "--planned", str(p), "--order"]) == Exit.USAGE
    assert "--planned takes no --order, --base or --head" in capsys.readouterr().err
    p.write_text("# nothing\n", encoding="utf-8")
    assert cli.main([*base, "--planned", str(p)]) == Exit.USAGE
    assert "--planned names no file" in capsys.readouterr().err
    assert cli.main([*base, "--planned", str(tmp_path / "missing.txt")]) == Exit.USAGE
    assert "cannot read" in capsys.readouterr().err
    p.write_text("app/main.py\n", encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    assert cli.main([*base, "--planned", str(p), "--others", str(bad)]) == Exit.USAGE
    assert "is not JSON" in capsys.readouterr().err
    bad.write_text('{"cards": [{"files": []}]}', encoding="utf-8")
    assert cli.main([*base, "--planned", str(p), "--others", str(bad)]) == Exit.USAGE
    assert "has no `card` name" in capsys.readouterr().err


def test_reads_the_planned_list_from_stdin(tmp_path, capsys, monkeypatch):
    import io
    repo = _repo(tmp_path)
    monkeypatch.setattr("sys.stdin", io.StringIO("Planned files: core/io.py\n"))
    code = cli.main(["merge-check", "core", "--planned", "-", "--onto", "main", "--repo", str(repo), "--json"])
    assert code == Exit.OK
    assert json.loads(capsys.readouterr().out)["hits"][0]["files"] == ["core/io.py"]


def test_the_events_line_counts_the_flags_and_no_map_note_prints(tmp_path, capsys):
    repo = _repo(tmp_path)
    _, _, err = _run(repo, capsys, "core")
    assert "map tokens" not in err                     # no .rco/: nothing logged, no map note
    (repo / ".rco").mkdir()
    _run(repo, capsys, "core", "app", "tools")
    line = json.loads((repo / ".rco" / "events.jsonl").read_text().splitlines()[-1])
    assert line["cmd"] == "merge-check" and line["exit"] == 0
    assert (line["planned"], line["compared"], line["flags"]) == (1, 3, 2)
    assert line["flagged"] == ["branch:app", "branch:core"]


def test_the_report_exits_ok_and_planned_needs_planned():
    obj = overlap.PlannedReport("t" * 40, None, ("a",), ("m",), 0, 0, (), ())
    assert obj.exit_code() is Exit.OK and obj.to_obj()["flags"] == 0
    with pytest.raises(UsageError):
        overlap.planned(None, [], None, "1", None, None)
