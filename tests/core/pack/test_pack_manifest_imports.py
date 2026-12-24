"""Card 1350: pack --for resolves Go, Rust and JS-workspace imports via manifests."""
from rco.core import fixture
from rco.core.pack import NOOP_NOTE, pack, pack_markdown


def _pad_go(name: str) -> str:
    body = "\n".join(
        f"func {name}{i}(x int) int {{\n"
        f"\ty := x * {i} + 1\n\treturn y - x / 3 + {i}\n}}"
        for i in range(40))
    return f"package {name}\n\n{body}\n"


def _pad_rs(name: str) -> str:
    body = "\n".join(
        f"pub fn {name}{i}(x: i32) -> i32 {{\n"
        f"    let y = x * {i} + 1;\n    y - x / 3 + {i}\n}}"
        for i in range(40))
    return f"{body}\n"


def _pad_ts(name: str) -> str:
    body = "\n".join(
        f"export function {name}{i}(x: number): number {{\n"
        f"    const y = x * {i} + 1\n    return y - ((x / 3) | 0) + {i}\n}}"
        for i in range(40))
    return f"{body}\n"


def _pack_for(tmp_path, name, files, for_path):
    repo, sha = fixture.make_repo(tmp_path / name, files)
    p = pack(repo, sha, [for_path])
    return p, pack_markdown(p, for_path)


def _lists(p, text, path: str) -> bool:
    """The imported file is in the map text or a Tree."""
    if path in text:
        return True
    return any(n.path == path for t in p.trees for n in t.nodes)


def test_pack_for_resolves_go_module_import(tmp_path):
    p, text = _pack_for(tmp_path, "go", {
        "go.mod": "module example.com/app\n\ngo 1.22\n",
        "cmd/app/main.go": (
            "package main\nimport (\n\t\"fmt\"\n\tsvc \"example.com/app/svc\"\n)\n"
            "import \"example.com/app/util\"\n"
        ),
        "svc/a.go": _pad_go("svc"),
        "util/u.go": _pad_go("util"),
    }, "cmd/app/main.go")
    assert NOOP_NOTE not in p.notes
    assert _lists(p, text, "svc/a.go") and _lists(p, text, "util/u.go")


def test_pack_for_resolves_rust_workspace_crate(tmp_path):
    p, text = _pack_for(tmp_path, "rs", {
        "Cargo.toml": '[package]\nname = "app"\n',
        "src/lib.rs": "pub mod net;\nuse shared::Item;\n",
        "src/net/mod.rs": "pub fn n() {}\n",
        "shared/Cargo.toml": '[package]\nname = "shared"\n',
        "shared/src/lib.rs": _pad_rs("thing") + "pub struct Item;\n",
    }, "src/lib.rs")
    assert NOOP_NOTE not in p.notes
    assert _lists(p, text, "shared/src/lib.rs")


def test_pack_for_resolves_js_workspace_package(tmp_path):
    p, text = _pack_for(tmp_path, "js", {
        "web/a.ts": (
            "import ui from '@acme/ui/button'\n\n"
            "export function use() { return ui }\n"
        ),
        "packages/ui/package.json": '{"name": "@acme/ui"}\n',
        "packages/ui/button.tsx": _pad_ts("button"),
    }, "web/a.ts")
    assert NOOP_NOTE not in p.notes
    assert _lists(p, text, "packages/ui/button.tsx")


def test_measure_resolves_go_module_import(tmp_path):
    """A later commit's pack still lists in-repo Go module imports (card 1350).

    The old replay library asserted this on without.imported_files; replay is
    gone (card 1396). pack is what still resolves the manifests.
    """
    files = {
        "go.mod": "module example.com/app\n\ngo 1.22\n",
        "cmd/app/main.go": (
            "package main\nimport (\n\t\"fmt\"\n\tsvc \"example.com/app/svc\"\n)\n"
            "import \"example.com/app/util\"\n"
        ),
        "svc/a.go": _pad_go("svc"),
        "util/u.go": _pad_go("util"),
    }
    repo, parent = fixture.make_repo(tmp_path / "rg", files)
    sha = fixture.commit(repo, {"cmd/app/main.go": files["cmd/app/main.go"] + "// edit\n"})
    p = pack(repo, sha, ["cmd/app/main.go"], as_if_head=True, base=parent)
    text = pack_markdown(p, "cmd/app/main.go")
    assert NOOP_NOTE not in p.notes
    assert _lists(p, text, "svc/a.go") and _lists(p, text, "util/u.go")
