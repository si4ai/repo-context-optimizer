"""Java spec: registration, test files and build files (rco.lang.java), card 1362."""
from rco.ci.affected import is_test
from rco.extract import EXTRACTORS
from rco.lang.java.extract import JavaExtractor
from rco.registry import lang_of


def test_java_is_registered_and_claims_java_files():
    assert "java" in [e.name for e in EXTRACTORS]
    assert JavaExtractor().claims("a/B.java") and not JavaExtractor().claims("a/B.kt")
    assert lang_of("src/main/java/a/B.java") == "java"


def test_java_test_files_are_tests_for_affected():
    for p in ("m/src/test/java/p/AThing.java", "p/AThingTest.java", "p/ATests.java", "p/AIT.java",
              "guava-tests/test/p/A.java"):
        assert is_test(p), p
    assert not is_test("m/src/main/java/p/A.java")
