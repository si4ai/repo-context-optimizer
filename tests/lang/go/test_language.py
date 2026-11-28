"""Go spec: test files, build files and package scope (rco.lang.go)."""
from rco.ci.affected import is_infra, is_test
from rco.core.edges import is_manifest
from rco.registry import pick


def test_go_tests_end_in_test_go_and_one_directory_is_one_package():
    assert is_test("svc/store_test.go") and not is_test("svc/store.go")
    assert is_manifest("go.mod") and is_infra("go.sum")
    assert pick("go").package_scope and pick("go").member_sep == r"\."
