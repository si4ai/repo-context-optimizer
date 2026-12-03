"""Rust test selection on tests/fixtures/rust_select: zero misses against the full suite.

TRUTH is what `cargo test` showed: each mutation was applied to the fixture
and every test target was run; a target that failed must be selected: the
file holding its failing `#[test]` function (for `integration`, the module
tests/sums.rs under the root tests/all.rs).
"""
from pathlib import Path

from rco.ci.affected import affected
from rco.core import fixture

HERE = Path(__file__).resolve().parents[2] / "fixtures" / "rust_select"
TARGETS = {"integration": ("tests/sums.rs",),
           "products": ("tests/products.rs",), "render": ("tests/render.rs",)}
# file -> (text replaced, replacement, targets `cargo test` failed with that change)
TRUTH = {"src/ops/add.rs": ("a + b", "a + b + 1", ("integration", "products")),
         "src/ops/mul_impl.rs": ("fold(0", "fold(1", ("products",)),
         "src/fmt_impl.rs": ("<{x}>", "[{x}]", ("render",)),
         "src/fmt.rs": ("render(x)", "render(x + 1)", ("render",)),
         "src/ops/mod.rs": ("pub use super::mul_impl::mul;", "", ("products",)),
         "src/lib.rs": ("pub use fmt::show;", "", ("render",)),
         "tests/util.rs": ("x * 2", "x * 3", ("integration",))}


def _files() -> dict[str, bytes]:
    return {p.relative_to(HERE).as_posix(): p.read_bytes() for p in sorted(HERE.rglob("*")) if p.is_file()}


def test_rust_selection_has_zero_misses(tmp_path):
    files = _files()
    repo, base = fixture.make_repo(tmp_path / "rust_select", files)
    misses = []
    for path, (old, new, failed) in TRUTH.items():
        text = files[path].decode()
        assert old in text, path
        head = fixture.commit(repo, {path: text.replace(old, new)}, message=path)
        got = affected(repo, base, head)
        assert not got.run_all, (path, got.reasons)
        need = {f for t in failed for f in TARGETS[t]}
        misses += [(path, f) for f in sorted(need - set(got.tests))]
        fixture.git(repo, "reset", "-q", "--hard", base)
    assert misses == []
