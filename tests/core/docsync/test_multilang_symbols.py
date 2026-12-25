"""multi-language doc-sync tests: bare renamed backtick symbols and Go/Rust qualified dead refs."""
from pathlib import Path

from rco.core import fixture, pack
from rco.core.docsync import run_doc_sync


def test_docsync_diff_catches_bare_renamed_backtick_symbols_across_languages(tmp_path: Path):
    cases = [
        (
            "ts",
            {
                "package.json": '{"name": "shop", "version": "1.0.0"}\n',
                "src/format.ts": "export function legacyTotal(xs: number[]): number { return xs.length; }\n",
                "README.md": "# shop\n\nCall `legacyTotal` for the old sum.\n",
            },
            {"src/format.ts": "export function legacySum(xs: number[]): number { return xs.length; }\n"},
            "legacyTotal",
        ),
        (
            "go",
            {
                "go.mod": "module shop\n\ngo 1.22\n",
                "internal/store/price.go": "package store\nfunc LegacyTotal(xs []int) int { return len(xs) }\n",
                "README.md": "# shop\n\nCall `LegacyTotal` for the old sum.\n",
            },
            {"internal/store/price.go": "package store\nfunc LegacySum(xs []int) int { return len(xs) }\n"},
            "LegacyTotal",
        ),
        (
            "rust",
            {
                "Cargo.toml": '[package]\nname = "shop"\nversion = "0.1.0"\n',
                "src/lib.rs": "pub mod price;\n",
                "src/price.rs": "pub fn legacy_total(xs: &[i64]) -> i64 { xs.len() as i64 }\n",
                "README.md": "# shop\n\nCall `legacy_total` for the old sum.\n",
            },
            {"src/price.rs": "pub fn legacy_sum(xs: &[i64]) -> i64 { xs.len() as i64 }\n"},
            "legacy_total",
        ),
        (
            "py",
            {
                "shop/__init__.py": "",
                "shop/price.py": "def legacy_total(xs):\n    return len(xs)\n",
                "README.md": "# shop\n\nCall `legacy_total` for the old sum.\n",
            },
            {"shop/price.py": "def legacy_sum(xs):\n    return len(xs)\n"},
            "legacy_total",
        ),
    ]
    for name, initial, updated, old_sym in cases:
        repo, base = fixture.make_repo(tmp_path / name, initial)
        head = fixture.commit(repo, updated, f"rename {old_sym}")
        rep = run_doc_sync(pack.PackReport(pack.pack(repo, head, fit_to_imports=False)), repo, head, diff_base=base)
        dead_names = [sym for sym, _, _ in rep.dead_symbol_refs]
        assert old_sym in dead_names, f"{name}: expected {old_sym} in {dead_names}"


def test_docsync_catches_go_pkg_and_rust_mod_qualified_dead_refs(tmp_path: Path):
    go_repo, go_sha = fixture.make_repo(tmp_path / "go-qual", {
        "go.mod": "module shop\n\ngo 1.22\n",
        "internal/store/memory.go": "package store\ntype MemoryStore struct{}\nfunc (m *MemoryStore) FindByID(id string) bool { return id != \"\" }\n",
        "internal/store/price.go": 'package store\nfunc FormatPrice(cents int) string { return "$" }\n',
        "README.md": (
            "# shop\n\n"
            "Use `store.FormatPrice()`, `store.NoSuch()`, `MemoryStore.FindByID`, `MemoryStore.NoSuch`.\n"
        ),
    })
    go_rep = run_doc_sync(pack.PackReport(pack.pack(go_repo, go_sha, fit_to_imports=False)), go_repo, go_sha)
    go_dead = {sym for sym, _, _ in go_rep.dead_symbol_refs}
    assert "store.NoSuch()" in go_dead
    assert "MemoryStore.NoSuch" in go_dead
    assert "store.FormatPrice()" not in go_dead
    assert "MemoryStore.FindByID" not in go_dead

    rs_repo, rs_sha = fixture.make_repo(tmp_path / "rs-qual", {
        "Cargo.toml": '[package]\nname = "shop"\nversion = "0.1.0"\n',
        "src/lib.rs": "pub mod price;\npub mod store;\n",
        "src/price.rs": "pub fn format_price(c: i64) -> i64 { c }\n",
        "src/store/mod.rs": "pub mod memory;\n",
        "src/store/memory.rs": "pub struct MemoryStore;\nimpl MemoryStore { pub fn find_by_id(&self) -> bool { true } }\n",
        "README.md": (
            "# shop\n\n"
            "Use `price::format_price()`, `price::no_such()`, `MemoryStore::find_by_id`, `MemoryStore::no_such`.\n"
        ),
    })
    rs_rep = run_doc_sync(pack.PackReport(pack.pack(rs_repo, rs_sha, fit_to_imports=False)), rs_repo, rs_sha)
    rs_dead = {sym for sym, _, _ in rs_rep.dead_symbol_refs}
    assert "price::no_such()" in rs_dead
    assert "MemoryStore::no_such" in rs_dead
    assert "price::format_price()" not in rs_dead
    assert "MemoryStore::find_by_id" not in rs_dead


def test_docsync_diff_ignores_removed_docstrings_and_comments(tmp_path: Path):
    """Removed docstring, comment, and string lines that mention `class member` or `def foobar`
    declare nothing, so docs that name `member` or `foobar` are not flagged; a real removed
    declaration in the same diff is still flagged."""
    repo, base = fixture.make_repo(tmp_path / "prose", {
        "shop/__init__.py": "",
        "shop/price.py": (
            '"""Docs -> Code: dead qualified symbol and class member mentions."""\n'
            "# helper for def foobar and class member lookups\n"
            "LEGACY = 'class member and def foobar'\n"
            "def legacy_total(xs):\n    return len(xs)\n"
        ),
        "src/format.ts": (
            "// removed class member and function legacyJs notes\n"
            "/* def legacyJs and class member */\n"
            " * class member continuation\n"
            "export function keepTotal(xs: number[]): number { return xs.length; }\n"
        ),
        "db/schema.sql": "-- create table member and def foobar\nselect 1;\n",
        "README.md": (
            "# shop\n\nSee `member`, `foobar`, `legacyJs`, and call `legacy_total` for the old sum.\n"
        ),
    })
    head = fixture.commit(repo, {
        "shop/price.py": "def legacy_sum(xs):\n    return len(xs)\n",
        "src/format.ts": "export function keepTotal(xs: number[]): number { return xs.length; }\n",
        "db/schema.sql": "select 1;\n",
    }, "drop prose lines and rename legacy_total")
    rep = run_doc_sync(pack.PackReport(pack.pack(repo, head, fit_to_imports=False)), repo, head, diff_base=base)
    dead_names = [sym for sym, _, _ in rep.dead_symbol_refs]
    assert "legacy_total" in dead_names, dead_names
    for prose in ("member", "foobar", "legacyJs"):
        assert prose not in dead_names, f"{prose} came from a removed docstring, comment, or string: {dead_names}"
