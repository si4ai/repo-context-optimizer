"""External imports of one Swift file (rco.lang.swift.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_swift_externals_are_the_modules_no_package_target_answers_to():
    files = {"Package.swift": ('// swift-tools-version:5.9\nimport PackageDescription\nlet package = Package(name: "App", '
                               'targets: [.target(name: "Core"), .executableTarget(name: "App", dependencies: ["Core"])])\n'),
             "Sources/Core/Core.swift": "public struct C {}\n",
             "Sources/App/main.swift": "import Foundation\nimport Core\nimport Vapor\n@testable import XCTest\n"}
    assert _ext(files, "Sources/App/main.swift") == ("Foundation", "Vapor", "XCTest")
