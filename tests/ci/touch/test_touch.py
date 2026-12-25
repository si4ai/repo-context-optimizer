"""Tests for rco touch: planned-fix callers, files, and selected tests (card 1585)."""
from __future__ import annotations

import json
from pathlib import Path

from rco import cli
from rco.ci import affected, touch
from rco.core.output import Exit
from rco.core import fixture


def _synthetic_repo(tmp_path: Path) -> tuple[Path, str]:
    files = {
        "pkg/__init__.py": "",
        "pkg/core.py": (
            "def leaf(x):\n"
            "    return x + 1\n\n"
            "def unrelated(x):\n"
            "    return x * 2\n\n"
            "class Worker:\n"
            "    def compute(self, x):\n"
            "        return x + 10\n"
            "    def idle(self):\n"
            "        return 0\n"
        ),
        "pkg/mid.py": (
            "from pkg.core import leaf, Worker\n\n"
            "def caller_direct(x):\n"
            "    return leaf(x) + 1\n\n"
            "def run_worker(x):\n"
            "    return Worker().compute(x)\n"
        ),
        "pkg/top.py": (
            "from pkg.mid import caller_direct\n\n"
            "def caller_transitive(x):\n"
            "    return caller_direct(x) * 3\n"
        ),
        "pkg/dup_a.py": "def shared_name():\n    return 1\n",
        "pkg/dup_b.py": "def shared_name():\n    return 2\n",
        "tests/test_core.py": (
            "from pkg.core import leaf, unrelated, Worker\n"
            "from pkg.top import caller_transitive\n"
            "from pkg.mid import run_worker\n\n"
            "def test_leaf():\n"
            "    assert leaf(1) == 2\n\n"
            "def test_transitive():\n"
            "    assert caller_transitive(1) == 9\n\n"
            "def test_unrelated():\n"
            "    assert unrelated(2) == 4\n\n"
            "def test_worker_compute():\n"
            "    assert run_worker(5) == 15\n\n"
            "def test_worker_idle():\n"
            "    assert Worker().idle() == 0\n"
        ),
    }
    return fixture.make_repo(tmp_path / "repo", files)


def test_touch_matches_rco_tests_on_diff_function(tmp_path: Path):
    repo, base = _synthetic_repo(tmp_path)
    res = touch.touch(repo, ["leaf"], sha=base)
    assert res.unmatched == ()
    assert res.ambiguous == ()
    assert [(c.file, c.symbol) for c in res.callers] == [
        ("pkg/mid.py", "caller_direct"),
        ("pkg/top.py", "caller_transitive"),
    ]
    assert res.files == ("pkg/core.py", "pkg/mid.py", "pkg/top.py")

    # Now make a real diff changing leaf() and compare with rco tests.
    core = (repo / "pkg" / "core.py").read_text(encoding="utf-8")
    head = fixture.commit(repo, {"pkg/core.py": core.replace("return x + 1\n", "return x + 2\n")}, "change leaf")
    diff_res = affected.affected(repo, base, head)
    assert res.tests == diff_res.tests
    assert res.nodes == diff_res.nodes
    assert "tests/test_core.py::test_leaf" in res.nodes
    assert "tests/test_core.py::test_transitive" in res.nodes
    assert "tests/test_core.py::test_unrelated" not in res.nodes


def test_touch_matches_rco_tests_on_diff_method(tmp_path: Path):
    repo, base = _synthetic_repo(tmp_path)
    res = touch.touch(repo, ["Worker.compute"], sha=base)
    assert res.unmatched == ()
    assert res.ambiguous == ()
    assert ("pkg/mid.py", "run_worker") in [(c.file, c.symbol) for c in res.callers]

    core = (repo / "pkg" / "core.py").read_text(encoding="utf-8")
    head = fixture.commit(repo, {"pkg/core.py": core.replace("return x + 10", "return x + 20")}, "change Worker.compute")
    diff_res = affected.affected(repo, base, head)
    assert res.tests == diff_res.tests
    assert res.nodes == diff_res.nodes
    assert "tests/test_core.py::test_worker_compute" in res.nodes
    assert "tests/test_core.py::test_worker_idle" not in res.nodes


def test_touch_reports_unmatched_and_ambiguous_without_guessing(tmp_path: Path, capsys):
    repo, _ = _synthetic_repo(tmp_path)
    code = cli.main(["touch", "no_such_fn", "shared_name", "--repo", str(repo), "--format", "json"])
    assert code == Exit.FINDINGS
    obj = json.loads(capsys.readouterr().out)
    assert obj["schema"] == "rco.touch.v1"
    assert obj["unmatched"] == ["no_such_fn"]
    assert len(obj["ambiguous"]) == 1
    assert obj["ambiguous"][0]["query"] == "shared_name"
    assert [c["file"] for c in obj["ambiguous"][0]["candidates"]] == ["pkg/dup_a.py", "pkg/dup_b.py"]
    assert obj["matched"] == []
    assert obj["tests"] == []

    # Qualified name disambiguates cleanly.
    code = cli.main(["touch", "pkg/dup_a.py:shared_name", "--repo", str(repo), "--format", "json"])
    assert code == Exit.OK
    obj = json.loads(capsys.readouterr().out)
    assert len(obj["matched"]) == 1
    assert obj["matched"][0]["file"] == "pkg/dup_a.py"


def test_touch_defaults_to_markdown_and_supports_from_file_and_list(tmp_path: Path, capsys):
    repo, _ = _synthetic_repo(tmp_path)
    code = cli.main(["touch", "leaf", "--repo", str(repo)])
    assert code == Exit.OK
    md = capsys.readouterr().out
    assert md.startswith("# rco touch ")
    assert "pkg/mid.py:caller_direct" in md
    assert "tests/test_core.py::test_leaf" in md

    sym_file = tmp_path / "syms.txt"
    sym_file.write_text("# planned fix\nleaf\n", encoding="utf-8")
    code = cli.main(["touch", "--from-file", str(sym_file), "--list", "--repo", str(repo)])
    assert code == Exit.OK
    lines = [l for l in capsys.readouterr().out.splitlines() if l.strip()]
    assert "tests/test_core.py::test_leaf" in lines
    assert "tests/test_core.py::test_transitive" in lines

    # No symbols -> usage error (exit 2)
    code = cli.main(["touch", "--repo", str(repo)])
    assert code == Exit.USAGE
    capsys.readouterr()


def test_touch_read_once_and_facts_cache(tmp_path: Path, monkeypatch):
    from rco.core.reader import GitSource

    repo, base = _synthetic_repo(tmp_path)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    reads: list[str] = []
    orig_read = GitSource.read

    def counting_read(self, blobs):
        reads.extend(blobs)
        return orig_read(self, blobs)

    monkeypatch.setattr(GitSource, "read", counting_read)

    # Cold run: each blob read at most once.
    res1 = touch.touch(repo, ["leaf"], sha=base)
    assert len(reads) == len(set(reads)), f"duplicate blob reads: {reads}"
    assert len(reads) > 0

    # Warm run: facts store already has every blob by sha -> zero blob reads.
    reads.clear()
    res2 = touch.touch(repo, ["leaf"], sha=base)
    assert reads == [], f"warm run read blobs: {reads}"
    assert res1 == res2


def test_touch_resolves_symbols_across_ts_go_and_rust(tmp_path):
    ts_repo, _ = fixture.make_repo(tmp_path / "ts", {
        "package.json": '{"name": "demo"}\n',
        "src/util.ts": "export function normPath(p: string): string { return p; }\n",
        "src/index.ts": 'import { normPath } from "./util";\nexport function run(p: string) { return normPath(p); }\n',
        "test/index.spec.ts": 'import { run } from "../src/index";\nrun("a");\n',
        "test/other.spec.ts": 'export const ok = true;\n',
    })
    res_ts = touch.touch(ts_repo, ["normPath"])
    assert len(res_ts.matched) == 1
    assert res_ts.matched[0].defn.file == "src/util.ts"
    assert res_ts.matched[0].defn.symbol == "normPath"
    assert "src/index.ts" in res_ts.files
    assert "test/index.spec.ts" in res_ts.tests
    assert "test/other.spec.ts" not in res_ts.tests

    go_repo, _ = fixture.make_repo(tmp_path / "go", {
        "go.mod": "module example.com/demo\n\ngo 1.22\n",
        "core.go": "package demo\nfunc MakeID() string { return \"id\" }\n",
        "core_test.go": "package demo\nimport \"testing\"\nfunc TestMakeID(t *testing.T) { _ = MakeID() }\n",
    })
    res_go = touch.touch(go_repo, ["MakeID"])
    assert len(res_go.matched) == 1
    assert res_go.matched[0].defn.file == "core.go"
    assert "core_test.go" in res_go.tests

    rs_repo, _ = fixture.make_repo(tmp_path / "rs", {
        "Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n',
        "src/lib.rs": "pub struct Engine;\nimpl Engine { pub fn check(&self) -> bool { true } }\n",
        "tests/engine_test.rs": "use demo::Engine;\n#[test] fn t() { assert!(Engine.check()); }\n",
    })
    res_rs = touch.touch(rs_repo, ["src/lib.rs:check"])
    assert len(res_rs.matched) == 1
    assert res_rs.matched[0].defn.file == "src/lib.rs"
    assert res_rs.matched[0].defn.symbol == "Engine.check"
    assert "tests/engine_test.rs" in res_rs.tests


def test_touch_lists_reference_callers_for_ts_symbol(tmp_path: Path, capsys):
    repo, _ = fixture.make_repo(tmp_path / "ts", {
        "package.json": '{"name": "demo"}\n',
        "src/util.ts": "export function normPath(p: string): string { return p; }\n",
        "src/index.ts": (
            'import { normPath } from "./util";\n'
            "export function run(p: string) {\n"
            "  return normPath(p);\n"
            "}\n"
        ),
        "src/other.ts": "export const unrelated = 1;\n",
        "test/index.spec.ts": 'import { normPath } from "../src/util";\nnormPath("a");\n',
    })
    res = touch.touch(repo, ["normPath"])
    assert [(c.file, c.line, c.kind, c.symbol) for c in res.callers] == [
        ("src/index.ts", 1, "reference", "normPath"),
        ("src/index.ts", 3, "reference", "normPath"),
    ]  # the declaration, the test file and the unrelated file are not callers

    assert cli.main(["touch", "normPath", "--repo", str(repo), "--format", "json"]) == Exit.OK
    out = json.loads(capsys.readouterr().out)
    assert out["callers"][1] == {"file": "src/index.ts", "symbol": "normPath", "kind": "reference", "line": 3}

    assert cli.main(["touch", "normPath", "--repo", str(repo)]) == Exit.OK
    md = capsys.readouterr().out
    assert "- `src/index.ts:3` (reference to `normPath`)" in md


def test_touch_lists_reference_callers_for_go_package_and_rust_member(tmp_path: Path):
    go_repo, _ = fixture.make_repo(tmp_path / "go", {
        "go.mod": "module example.com/demo\n\ngo 1.22\n",
        "core.go": 'package demo\nfunc MakeID() string { return "id" }\n',
        "use.go": "package demo\nfunc Label() string { return MakeID() + \"-x\" }\n",
        "core_test.go": 'package demo\nimport "testing"\nfunc TestMakeID(t *testing.T) { _ = MakeID() }\n',
    })
    res_go = touch.touch(go_repo, ["MakeID"])
    assert [(c.file, c.line) for c in res_go.callers] == [("use.go", 2)]

    rs_repo, _ = fixture.make_repo(tmp_path / "rs", {
        "Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n',
        "src/lib.rs": "mod run;\npub struct Engine;\nimpl Engine { pub fn check(&self) -> bool { true } }\n",
        "src/run.rs": "use crate::Engine;\npub fn go(e: &Engine) -> bool {\n    e.check()\n}\n",
        "tests/engine_test.rs": "use demo::Engine;\n#[test] fn t() { assert!(Engine.check()); }\n",
    })
    res_rs = touch.touch(rs_repo, ["src/lib.rs:check"])
    assert [(c.file, c.line) for c in res_rs.callers] == [("src/run.rs", 3)]


def test_touch_python_callers_keep_their_unit_form(tmp_path: Path):
    repo, _ = _synthetic_repo(tmp_path)
    res = touch.touch(repo, ["leaf"])
    assert res.callers and all(c.line == 0 and c.kind != "reference" for c in res.callers)
    assert all("line" not in c.to_obj() for c in res.callers)


def test_touch_go_cross_file_package_callers_beyond_first_file(tmp_path: Path):
    go_repo, _ = fixture.make_repo(tmp_path / "go-multi", {
        "go.mod": "module shop\n\ngo 1.22\n",
        "internal/store/memory.go": "package store\ntype MemoryStore struct{}\n",
        "internal/store/price.go": 'package store\nfunc FormatPrice(cents int) string { return "$" }\n',
        "internal/service/user.go": (
            'package service\nimport "shop/internal/store"\n'
            "func ShowPrice() string { return store.FormatPrice(100) }\n"
        ),
        "cmd/shop/main.go": (
            'package main\nimport "shop/internal/store"\n'
            "func main() { _ = store.FormatPrice(50) }\n"
        ),
    })
    res = touch.touch(go_repo, ["FormatPrice"])
    assert [(c.file, c.line) for c in res.callers] == [
        ("cmd/shop/main.go", 3),
        ("internal/service/user.go", 3),
    ]


def test_touch_rust_double_colon_member_query(tmp_path: Path):
    rs_repo, _ = fixture.make_repo(tmp_path / "rs-member", {
        "Cargo.toml": '[package]\nname = "shop"\nversion = "0.1.0"\n',
        "src/lib.rs": "pub mod store;\n",
        "src/store.rs": (
            "pub struct MemoryStore;\n"
            "impl MemoryStore {\n"
            "    pub fn find_by_id(&self, id: u64) -> bool { id > 0 }\n"
            "}\n"
        ),
        "src/main.rs": "use shop::store::MemoryStore;\nfn main() { let s = MemoryStore; s.find_by_id(1); }\n",
    })
    res = touch.touch(rs_repo, ["MemoryStore::find_by_id"])
    assert len(res.matched) == 1
    assert res.matched[0].defn.file == "src/store.rs"
    assert res.matched[0].defn.symbol == "MemoryStore.find_by_id"
