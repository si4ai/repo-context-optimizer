"""Card 1682: `rco tests` prints a compact, paged Markdown summary by default; JSON stays complete."""
import json

import pytest

from rco import cli
from rco.core import fixture

N = 30


@pytest.fixture
def big(tmp_path):
    files = {"pkg/__init__.py": "", "pkg/a.py": "def run() -> int:\n    return 1\n"}
    for i in range(N):
        files[f"tests/test_m{i:02d}.py"] = "from pkg.a import run\n\n\ndef test_run():\n    assert run() == 1\n"
    root, base = fixture.make_repo(tmp_path / "r", files)
    head = fixture.commit(root, {"pkg/a.py": "def run() -> int:\n    return 2\n"})
    return root, base, head


def _run(capsys, *args):
    code = cli.main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_default_is_compact_markdown_with_totals_and_next_page(big, capsys):
    root, base, head = big
    code, md, _ = _run(capsys, "tests", base, head, "--repo", str(root))
    assert code == 0 and md.startswith("# rco tests ")
    _, full, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--all")
    _, js, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--json")
    selected = json.loads(js)["tests"]
    assert len(selected) > 20
    assert f"{len(selected)} of " in md and "test files selected" in md
    assert md.count("\n- `") == 20
    assert "more not shown" in md and "--page 2 --limit 20" in md and "--json" in md
    assert len(md) < len(full) and len(md) < len(js)


def test_md_shorthands_match_the_default(big, capsys):
    root, base, head = big
    _, md, _ = _run(capsys, "tests", base, head, "--repo", str(root))
    for flags in (["--md"], ["--format", "md"], ["--format", "markdown"]):
        assert _run(capsys, "tests", base, head, "--repo", str(root), *flags)[1] == md


def test_page_limit_and_filter_return_the_requested_slice(big, capsys):
    root, base, head = big
    items = json.loads(_run(capsys, "tests", base, head, "--repo", str(root), "--json")[1])
    listed = _run(capsys, "tests", base, head, "--repo", str(root), "--list")[1].split()
    _, p2, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--page", "2", "--limit", "5")
    got = [line[3:-1] for line in p2.splitlines() if line.startswith("- `")]
    assert got == listed[5:10] and "page 2 of" in p2
    _, f, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--filter", "TEST_M1", "--all")
    got = [line[3:-1] for line in f.splitlines() if line.startswith("- `")]
    assert got == [x for x in listed if "test_m1" in x.lower()] and got
    assert "matching --filter TEST_M1" in f
    _, every, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--limit", "0")
    assert [line[3:-1] for line in every.splitlines() if line.startswith("- `")] == listed
    assert items["tests"]


BAD = (["--page", "0"], ["--page", "-3"], ["--limit", "-1"])


@pytest.mark.parametrize("flags", BAD)
def test_invalid_paging_is_a_usage_error_that_names_a_valid_value(big, capsys, flags):
    root, base, head = big
    code, out, err = _run(capsys, "tests", base, head, "--repo", str(root), *flags)
    assert code == 2 and out == ""
    assert ("use --page 1" in err) or ("--limit 0" in err)


def test_json_stays_the_complete_selection(big, capsys):
    root, base, head = big
    _, js, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--json")
    obj = json.loads(js)
    assert obj["schema"].startswith("rco.tests") and len(obj["tests"]) > 20
    assert _run(capsys, "tests", base, head, "--repo", str(root), "--format", "json")[1] == js
    paged = _run(capsys, "tests", base, head, "--repo", str(root), "--json", "--page", "2",
                 "--limit", "3", "--filter", "m1")[1]
    assert paged == js
    listed = _run(capsys, "tests", base, head, "--repo", str(root), "--list")[1]
    assert len(listed.split()) >= len(obj["tests"])


def test_last_page_footer_names_its_slice_and_only_page_one_says_all_shown(big, capsys):
    root, base, head = big
    listed = _run(capsys, "tests", base, head, "--repo", str(root), "--list")[1].split()
    n = len(listed)
    _, last, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--page", "3", "--limit", "12")
    shown = [line for line in last.splitlines() if line.startswith("- " + chr(96))]
    assert shown and "page 3 of 3" in last
    foot = last.rstrip("\n").splitlines()[-1]
    assert "all " not in foot
    assert foot.startswith(f"end of list: page 3 of 3 (showing 25-{n} of {n});")
    _, mid, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--page", "2", "--limit", "12")
    assert "more not shown" in mid and "all " not in mid.rstrip("\n").splitlines()[-1]
    _, every, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--all")
    assert every.rstrip("\n").splitlines()[-1].startswith(f"all {n} shown;")
    _, first, _ = _run(capsys, "tests", base, head, "--repo", str(root), "--limit", str(n))
    assert first.rstrip("\n").splitlines()[-1].startswith(f"all {n} shown;")
