"""PHP spec: registration, test files and build files (rco.lang.php), card 1365."""
from rco.ci.affected import is_test
from rco.extract import EXTRACTORS
from rco.lang.php.extract import PhpExtractor
from rco.registry import lang_of


def test_php_is_registered_and_claims_php_files():
    assert "php" in [e.name for e in EXTRACTORS]
    assert PhpExtractor().claims("a/B.php") and not PhpExtractor().claims("a/B.py")
    assert lang_of("src/Illuminate/Support/Str.php") == "php"


def test_php_test_files_are_tests_for_affected():
    for p in ("tests/Support/StrTest.php", "src/ThingTest.php", "tests/Foundation/Fixtures/x.php"):
        assert is_test(p), p
    assert not is_test("src/Illuminate/Support/Str.php")


def test_composer_lock_and_phpunit_dist_are_build_files():
    from rco.ci.affected import BUILD_FILES, is_infra
    names = BUILD_FILES["php"]
    for n in ("composer.lock", "phpunit.xml.dist"):
        assert n in names, n
        assert is_infra(n) and is_infra(f"pkg/{n}"), n
