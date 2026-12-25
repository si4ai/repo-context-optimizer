"""transitive non-Python test-function narrowing for rco tests and rco touch."""
from pathlib import Path

from rco.ci import affected, touch
from rco.core import fixture


def test_ts_tests_and_touch_narrow_transitively_and_drop_unrelated_tax_test(tmp_path: Path):
    repo, base = fixture.make_repo(tmp_path / "ts-narrow", {
        "package.json": '{"name": "shop", "version": "1.0.0", "type": "module"}\n',
        "src/util/format.ts": 'export function formatPrice(cents: number): string { return "$" + cents; }\n',
        "src/services/userService.ts": (
            'import { formatPrice } from "../util/format";\n'
            "export function computeTax(cents: number): number { return Math.round(cents * 0.1); }\n"
            "export class UserService {\n"
            "  describe(id: number): string { return formatPrice(id); }\n"
            "}\n"
        ),
        "src/index.ts": 'export { UserService, computeTax } from "./services/userService";\nexport { formatPrice } from "./util/format";\n',
        "src/__tests__/format.test.ts": (
            'import { formatPrice } from "../util/format";\n'
            'test("formats a price", () => { formatPrice(100); });\n'
        ),
        "test/userService.spec.ts": (
            'import { UserService } from "../src/index";\n'
            'test("describes a user", () => { new UserService().describe(1); });\n'
            'test("unrelated check", () => { const x = 1 + 1; });\n'
        ),
        "test/tax.test.ts": (
            'import { computeTax } from "../src/services/userService";\n'
            'test("computes tax", () => { computeTax(100); });\n'
        ),
    })
    head = fixture.commit(repo, {
        "src/util/format.ts": 'export function formatPrice(cents: number): string { return "USD " + cents; }\n',
    }, "edit formatPrice")

    aff = affected.affected(repo, base, head)
    assert aff.tests == ("src/__tests__/format.test.ts", "test/userService.spec.ts")
    assert aff.nodes == (
        "src/__tests__/format.test.ts::formats a price",
        "test/userService.spec.ts::describes a user",
    )
    assert aff.whole == ()

    # cautious mode keeps every affected test file for recall
    aff_c = affected.affected(repo, base, head, cautious=True)
    assert "test/tax.test.ts" in aff_c.tests

    # rco touch narrows non-Python test functions identically
    tr = touch.touch(repo, ["formatPrice"])
    assert tr.tests == ("src/__tests__/format.test.ts", "test/userService.spec.ts")
    assert tr.nodes == (
        "src/__tests__/format.test.ts::formats a price",
        "test/userService.spec.ts::describes a user",
    )
    assert tr.whole == ()


def test_go_tests_and_touch_narrow_transitively_and_drop_unrelated_test(tmp_path: Path):
    repo, base = fixture.make_repo(tmp_path / "go-narrow", {
        "go.mod": "module shop\n\ngo 1.22\n",
        "internal/store/memory.go": "package store\ntype MemoryStore struct{}\nfunc NewMemoryStore() *MemoryStore { return &MemoryStore{} }\n",
        "internal/store/memory_test.go": 'package store\nimport "testing"\nfunc TestMemoryStore(t *testing.T) { _ = NewMemoryStore() }\n',
        "internal/store/price.go": 'package store\nfunc FormatPrice(cents int) string { return "$" }\n',
        "internal/store/price_test.go": 'package store\nimport "testing"\nfunc TestFormatPrice(t *testing.T) { _ = FormatPrice(10) }\n',
        "internal/service/user.go": (
            'package service\nimport "shop/internal/store"\n'
            "func ComputeTax(cents int) int { return cents / 10 }\n"
            "func ShowPrice() string { return store.FormatPrice(10) }\n"
        ),
        "internal/service/user_test.go": (
            'package service\nimport "testing"\n'
            "func TestComputeTax(t *testing.T) { _ = ComputeTax(10) }\n"
            "func TestShowPrice(t *testing.T) { _ = ShowPrice() }\n"
        ),
    })
    head = fixture.commit(repo, {
        "internal/store/price.go": 'package store\nfunc FormatPrice(cents int) string { return "USD" }\n',
    }, "edit FormatPrice")

    aff = affected.affected(repo, base, head)
    assert aff.tests == ("internal/service/user_test.go", "internal/store/price_test.go")
    assert aff.nodes == (
        "internal/service/user_test.go::TestShowPrice",
        "internal/store/price_test.go::TestFormatPrice",
    )
    assert aff.whole == ()

    tr = touch.touch(repo, ["FormatPrice"])
    assert tr.tests == ("internal/service/user_test.go", "internal/store/price_test.go")
    assert tr.nodes == (
        "internal/service/user_test.go::TestShowPrice",
        "internal/store/price_test.go::TestFormatPrice",
    )
    assert tr.whole == ()


def test_rust_tests_and_touch_narrow_transitively_and_drop_unrelated_tax_test(tmp_path: Path):
    repo, base = fixture.make_repo(tmp_path / "rs-narrow", {
        "Cargo.toml": '[package]\nname = "shop"\nversion = "0.1.0"\n',
        "src/lib.rs": "pub mod price;\npub mod service;\n",
        "src/price.rs": (
            'pub fn format_price(cents: i64) -> String { format!("${cents}") }\n'
            "#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn formats_price() { let _ = format_price(10); } }\n"
        ),
        "src/service.rs": (
            "use crate::price::format_price;\n"
            "pub fn compute_tax(cents: i64) -> i64 { cents / 10 }\n"
            "pub fn describe() -> String { format_price(10) }\n"
        ),
        "tests/price.rs": "use shop::price::format_price;\n#[test]\nfn formats_price_integration() { let _ = format_price(10); }\n",
        "tests/service.rs": "use shop::service::describe;\n#[test]\nfn describes_user() { let _ = describe(); }\n",
        "tests/tax.rs": "use shop::service::compute_tax;\n#[test]\nfn computes_tax() { let _ = compute_tax(10); }\n",
    })
    head = fixture.commit(repo, {
        "src/price.rs": (
            'pub fn format_price(cents: i64) -> String { format!("USD {cents}") }\n'
            "#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn formats_price() { let _ = format_price(10); } }\n"
        ),
    }, "edit format_price")

    aff = affected.affected(repo, base, head)
    assert aff.tests == ("tests/price.rs", "tests/service.rs")
    assert aff.nodes == (
        "src/price.rs::formats_price",
        "tests/price.rs::formats_price_integration",
        "tests/service.rs::describes_user",
    )
    assert aff.whole == ()

    tr = touch.touch(repo, ["format_price"])
    assert tr.tests == ("tests/price.rs", "tests/service.rs")
    assert tr.nodes == (
        "src/price.rs::formats_price",
        "tests/price.rs::formats_price_integration",
        "tests/service.rs::describes_user",
    )
    assert tr.whole == ()
