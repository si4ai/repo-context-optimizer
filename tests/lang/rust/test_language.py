"""Rust spec: integration tests, build files and the :: separator (rco.lang.rust)."""
from rco.ci.affected import is_infra, is_test
from rco.core.edges import is_manifest
from rco.registry import pick


def test_cargo_integration_tests_and_path_separators():
    assert is_test("crates/core/tests/api.rs") and not is_test("crates/core/tests/data/x.rs")
    assert not is_test("src/lib.rs")
    assert is_manifest("Cargo.toml") and is_infra("Cargo.lock")
    assert pick("rust").member_sep == r"(?:\.|::)" and not pick("rust").package_scope
