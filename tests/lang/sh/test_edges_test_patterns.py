"""Shell test files (rco.lang.sh.edges.TEST_PATTERNS): a bats file, test_x.sh and x_test.sh."""
import pytest

from rco import registry


def _is_test(path: str) -> bool:
    return registry.pick(registry.lang_of(path)).is_test(path.split("/"))


@pytest.mark.parametrize("path", ["t/a.bats", "test/cli.bats", "scripts/test_build.sh", "scripts/build_test.sh",
                                  "a/b/test_x.sh"])
def test_a_shell_test_file_is_a_test(path):
    assert registry.lang_of(path) == "sh"
    assert _is_test(path)


@pytest.mark.parametrize("path", ["scripts/build.sh", "scripts/testbuild.sh", "scripts/latest.sh", "scripts/test.sh",
                                  "lib/test_helper.bash", "lib/x_tests.sh", "a/test_x.ps1"])
def test_a_shell_script_that_is_not_named_for_tests_is_not_a_test(path):
    assert not _is_test(path)
