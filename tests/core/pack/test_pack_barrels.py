"""Barrel re-export resolution in rco map --for (TS/JS, Python, Rust)."""
from pathlib import Path

from rco.core import fixture, pack


def test_map_for_ts_barrel_includes_defining_file_and_skips_unrelated(tmp_path: Path):
    repo, sha = fixture.make_repo(tmp_path / "ts-barrel", {
        "package.json": '{"name": "shop", "version": "1.0.0", "type": "module"}\n',
        "src/services/userService.ts": (
            "export class UserService {\n"
            "  describe(id: number): string { return String(id); }\n"
            "}\n"
        ),
        "src/util/format.ts": (
            "export function formatPrice(cents: number): string { return String(cents); }\n"
        ),
        "src/index.ts": (
            'export { UserService } from "./services/userService";\n'
            'export * from "./util/format";\n'
        ),
        "test/userService.spec.ts": (
            'import { UserService } from "../src/index";\n'
            "export function run() { return new UserService().describe(1); }\n"
        ),
    })
    p = pack.pack(repo, sha, for_paths=["test/userService.spec.ts"], fit_to_imports=False)
    outlined = [n.path for t in p.trees for n in t.nodes if n.path]
    assert "src/index.ts" in outlined
    assert "src/services/userService.ts" in outlined
    assert "src/util/format.ts" not in outlined


def test_map_for_python_init_barrel_includes_defining_file(tmp_path: Path):
    repo, sha = fixture.make_repo(tmp_path / "py-barrel", {
        "pkg/__init__.py": "from pkg.svc import UserService\nfrom pkg.fmt import format_price\n__all__ = ['UserService', 'format_price']\n",
        "pkg/svc.py": "class UserService:\n    def describe(self) -> str:\n        return 'ok'\n",
        "pkg/fmt.py": "def format_price(cents: int) -> str:\n    return str(cents)\n",
        "app.py": "from pkg import UserService\n\ndef run():\n    return UserService().describe()\n",
    })
    p = pack.pack(repo, sha, for_paths=["app.py"], fit_to_imports=False)
    outlined = [n.path for t in p.trees for n in t.nodes if n.path]
    assert "pkg/svc.py" in outlined
    assert "pkg/fmt.py" not in outlined


def test_map_for_rust_lib_barrel_includes_defining_file(tmp_path: Path):
    repo, sha = fixture.make_repo(tmp_path / "rs-barrel", {
        "Cargo.toml": '[package]\nname = "shop"\nversion = "0.1.0"\n',
        "src/lib.rs": "pub mod service;\npub mod price;\npub use service::UserService;\npub use price::format_price;\n",
        "src/service.rs": "pub struct UserService;\nimpl UserService { pub fn describe(&self) -> &'static str { \"ok\" } }\n",
        "src/price.rs": "pub fn format_price(c: i64) -> i64 { c }\n",
        "tests/svc.rs": "use shop::UserService;\n#[test] fn t() { let s = UserService; let _ = s.describe(); }\n",
    })
    p = pack.pack(repo, sha, for_paths=["tests/svc.rs"], fit_to_imports=False)
    outlined = [n.path for t in p.trees for n in t.nodes if n.path]
    assert "src/service.rs" in outlined
    assert "src/price.rs" not in outlined
