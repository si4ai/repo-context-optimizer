"""C# spec: registration, test files and build files (rco.lang.csharp), card 1363."""
from rco.ci.affected import is_test
from rco.extract import EXTRACTORS
from rco.lang.csharp.extract import CSharpExtractor
from rco.registry import lang_of


def test_csharp_is_registered_and_claims_cs_files():
    assert "csharp" in [e.name for e in EXTRACTORS]
    assert CSharpExtractor().claims("a/B.cs") and not CSharpExtractor().claims("a/B.java")
    assert lang_of("src/Json/JsonConvert.cs") == "csharp"


def test_csharp_test_files_are_tests_for_affected():
    for p in ("Src/Json.Tests/A.cs", "Src/X/ThingTests.cs", "Src/X/ThingTest.cs", "tests/a/B.cs"):
        assert is_test(p), p
    assert not is_test("Src/Json/Thing.cs")
