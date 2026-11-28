"""Kotlin spec: registration, test files and build files (rco.lang.kotlin), card 1364."""
from rco.ci.affected import is_test
from rco.extract import EXTRACTORS
from rco.lang.kotlin.extract import KotlinExtractor
from rco.registry import lang_of


def test_kotlin_is_registered_and_claims_kt_files():
    assert "kotlin" in [e.name for e in EXTRACTORS]
    assert KotlinExtractor().claims("a/B.kt") and not KotlinExtractor().claims("a/B.java")
    assert lang_of("src/main/kotlin/a/B.kt") == "kotlin"


def test_kotlin_test_files_are_tests_for_affected():
    for p in ("m/src/test/kotlin/a/Thing.kt", "a/ThingTest.kt", "a/ThingTests.kt", "m/src/jvmTest/kotlin/a/B.kt"):
        assert is_test(p), p
    assert not is_test("m/src/main/kotlin/a/Thing.kt")
