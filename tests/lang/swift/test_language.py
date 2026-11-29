"""Swift spec: registration, test files and build files (rco.lang.swift), card 1367."""
from rco.ci.affected import is_infra, is_test
from rco.extract import EXTRACTORS
from rco.lang.swift.extract import SwiftExtractor
from rco.registry import lang_of


def test_swift_is_registered_and_claims_swift_files():
    assert "swift" in [e.name for e in EXTRACTORS]
    assert SwiftExtractor().claims("Source/Core/Session.swift") and not SwiftExtractor().claims("a/B.kt")
    assert lang_of("Source/Core/Session.swift") == "swift"


def test_swift_test_files_are_tests_for_affected():
    for p in ("Tests/SessionTests.swift", "Tests/AlamofireTests/X.swift", "a/ThingTests.swift",
              "Tests/BaseTestCase.swift"):
        assert is_test(p), p
    assert not is_test("Source/Core/Session.swift")


def test_swift_package_files_are_build_files():
    for p in ("Package.swift", "Package.resolved", "Package@swift-6.0.swift", "Alamofire.podspec"):
        assert is_infra(p), p
