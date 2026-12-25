"""Doc-sync: barrel re-export noise, and removed declarations with more modifiers."""
from __future__ import annotations

from pathlib import Path

import pytest

from rco.core import fixture, pack
from rco.core.docsync import run_doc_sync
from rco.core.docsync.symbols import _REMOVED_DECL_RE


def _exports(repo: Path, sha: str) -> list[tuple[str, str]]:
    rep = run_doc_sync(pack.PackReport(pack.pack(repo, sha, fit_to_imports=False)), repo, sha)
    return [(c.path, c.qn) for c in rep.undocumented_exports]


def test_doc_sync_skips_barrel_reexport_lists(tmp_path: Path):
    repo, sha = fixture.make_repo(tmp_path / "barrel", {
        "package.json": '{"name": "demo"}\n',
        "src/util.ts": "export function normPath(p: string): string { return p; }\n",
        "src/index.ts": 'export { normPath } from "./util";\nexport * from "./util";\n',
        "docs/guide.md": "# Guide\n\nCall `normPath` to normalize.\n",
    })
    assert ("src/index.ts", "exports") not in _exports(repo, sha)

    rs, rs_sha = fixture.make_repo(tmp_path / "rs-barrel", {
        "Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n',
        "src/engine.rs": "pub fn start_engine() -> bool { true }\n",
        "src/lib.rs": "mod engine;\npub use engine::start_engine;\n",
        "docs/guide.md": "# Guide\n\nCall `start_engine` to start.\n",
    })
    assert ("src/lib.rs", "pub use") not in _exports(rs, rs_sha)


def test_doc_sync_still_reports_named_undocumented_exports(tmp_path: Path):
    repo, sha = fixture.make_repo(tmp_path / "tf", {
        'main.tf': 'output "bucket_name" {\n  value = 1\n}\n',
        "docs/guide.md": "# Guide\n\nOverview.\n",
    })
    assert ("main.tf", "bucket_name") in _exports(repo, sha)


REMOVED = [
    "public sealed class SealedShape {",
    "public partial class PartialShape {",
    "data class DataPoint(val x: Int)",
    "sealed class SealedState",
    "suspend fun suspendLoad() {",
    "private inline fun inlineTwice() {",
    "pub const fn constBuild() -> u8 {",
    "export declare function declareThing(): void;",
    "fileprivate func fileHidden() {",
    "mutating func mutateNow() {",
    "@objc func objcTapped() {",
    "@available(*, deprecated) public func oldEntry() {",
    "const answer = 1",
    "export const exportedName = 1",
    "def plain_func():",
]


@pytest.mark.parametrize("line", REMOVED)
def test_removed_decl_accepts_more_modifiers(line: str):
    m = _REMOVED_DECL_RE.match(line)
    assert m is not None, line
    assert next(g for g in m.groups() if g)


@pytest.mark.parametrize("line", [
    "the public sealed class SealedShape is gone",
    "see data class DataPoint above",
    "returns a value from mutating func mutateNow",
])
def test_removed_decl_stays_anchored(line: str):
    assert _REMOVED_DECL_RE.match(line) is None


def test_doc_sync_diff_flags_removed_modified_declarations(tmp_path: Path):
    repo, base = fixture.make_repo(tmp_path / "mods", {
        "src/Shapes.cs": "public sealed class SealedShape {}\npublic partial class PartialShape {}\n",
        "src/Point.kt": "data class DataPoint(val x: Int)\nsuspend fun suspendLoad() {}\n",
        "src/tap.swift": "@objc func objcTapped() {}\nfileprivate func fileHidden() {}\n",
        "README.md": (
            "# demo\n\nSee `SealedShape`, `PartialShape`, `DataPoint`, `suspendLoad`, "
            "`objcTapped`, and `fileHidden`.\n"
        ),
    })
    head = fixture.commit(repo, {
        "src/Shapes.cs": "",
        "src/Point.kt": "",
        "src/tap.swift": "",
    }, "remove declarations")
    rep = run_doc_sync(pack.PackReport(pack.pack(repo, head, fit_to_imports=False)), repo, head,
                       diff_base=base)
    dead = {sym for sym, _, _ in rep.dead_symbol_refs}
    for name in ("SealedShape", "PartialShape", "DataPoint", "suspendLoad", "objcTapped", "fileHidden"):
        assert name in dead, (name, dead)
