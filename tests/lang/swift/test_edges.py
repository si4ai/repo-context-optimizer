"""Swift import edges and the SwiftPM module index (rco.lang.swift.edges), card 1367.

The Package.swift fixture is Alamofire/Alamofire's at
d0c82bba2866cf4e62da6e7f49c2b7f0f050c9ca (MIT license), license header cut.
"""
from rco.core.edges import file_edges, repo_facts
from rco.lang.swift.edges import _targets

PACKAGE = '''\
// swift-tools-version: 6.4
import PackageDescription

let package = Package(name: "Alamofire",
                      platforms: [.macOS(.v12),
                                  .iOS(.v15),
                                  .tvOS(.v15),
                                  .watchOS(.v9)],
                      products: [
                          .library(name: "Alamofire", targets: ["Alamofire"]),
                          .library(name: "AlamofireDynamic", type: .dynamic, targets: ["Alamofire"])
                      ],
                      targets: [.target(name: "Alamofire",
                                        path: "Source",
                                        exclude: ["Info.plist"],
                                        resources: [.process("PrivacyInfo.xcprivacy")],
                                        swiftSettings: [.enableUpcomingFeature("ExistentialAny")],
                                        linkerSettings: [.linkedFramework("CFNetwork",
                                                                          .when(platforms: [.iOS,
                                                                                            .macOS,
                                                                                            .tvOS,
                                                                                            .watchOS]))]),
                                .testTarget(name: "AlamofireTests",
                                            dependencies: ["Alamofire"],
                                            path: "Tests",
                                            exclude: ["Info.plist", "Test Plans"],
                                            resources: [.process("Resources")])],
                      swiftLanguageModes: [.v5])
'''

# shortened from Source/Core/*.swift and Tests/*.swift at the same commit
FILES = {
    "Package.swift": PACKAGE,
    "Source/Core/HTTPMethod.swift": "public struct HTTPMethod: RawRepresentable, Equatable, Hashable, Sendable {}\n",
    "Source/Core/HTTPHeaders.swift": ("public struct HTTPHeaders: Equatable, Hashable, Sendable {}\n"
                                      "public struct HTTPHeader: Equatable, Hashable, Sendable {}\n"),
    "Source/Core/Session.swift": ("open class Session: @unchecked Sendable {\n"
                                  "    open func request(method: HTTPMethod = .get, headers: HTTPHeaders? = nil) {}\n"
                                  "}\n"),
    "Source/Core/RequestTaskMap.swift": "struct RequestTaskMap {}\n",
    "Source/Core/Protected.swift": "private protocol Lock {}\nfinal class Protected<Value> {}\n",
    "Source/Alamofire.swift": "public let AF = Session.default\n",
    "Tests/HTTPHeadersTests.swift": ("import Alamofire\nimport XCTest\n\n"
                                     "class HTTPHeadersTests: BaseTestCase {\n"
                                     "    func testHeaders() { let h = HTTPHeaders([HTTPHeader(name: \"key\", value: \"\")]) }\n"
                                     "    func testMap() { _ = RequestTaskMap() }\n"
                                     "}\n"),
    "Tests/ProtectedTests.swift": ("@testable import Alamofire\nimport XCTest\n\n"
                                   "final class ProtectedTests: BaseTestCase { let p = Protected<Int>(0)\n"
                                   "    // HTTPMethod in a comment adds no edge\n    let s = \"Session\"\n}\n"),
    "Tests/BaseTestCase.swift": "import Alamofire\nimport XCTest\n\nclass BaseTestCase: XCTestCase {}\n",
}


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return facts, {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".swift")}


def test_package_swift_targets_and_paths_read_as_text():
    assert _targets("Package.swift", PACKAGE) == [("Alamofire", "Source"), ("AlamofireTests", "Tests")]
    nested = ('let p = Package(name: "K", targets: [\n'
              '    .target(name: "Core", dependencies: []),\n'
              '    .executableTarget(name: "Tool", dependencies: [.target(name: "Core")]),\n'
              '    .testTarget(name: "CoreTests", dependencies: ["Core"]),\n'
              '    // .target(name: "Gone"),\n'
              '])\n')
    assert _targets("pkgs/k/Package.swift", nested) == [
        ("Core", "pkgs/k/Sources/Core"), ("Tool", "pkgs/k/Sources/Tool"), ("CoreTests", "pkgs/k/Tests/CoreTests")]


def test_same_module_uses_declared_names_with_no_import():
    facts, g = _edges(FILES)
    assert facts.swift_module["Source/Core/Session.swift"] == "Source"
    assert facts.swift_module["Tests/ProtectedTests.swift"] == "Tests"
    assert "Package.swift" not in facts.swift_module
    assert g["Source/Core/Session.swift"] == ("Source/Core/HTTPHeaders.swift", "Source/Core/HTTPMethod.swift")
    assert g["Source/Alamofire.swift"] == ("Source/Core/Session.swift",)
    assert g["Package.swift"] == ()


def test_import_sees_public_names_and_testable_import_sees_internal_ones():
    _f, g = _edges(FILES)
    # RequestTaskMap is internal: a plain import does not see it
    assert g["Tests/HTTPHeadersTests.swift"] == ("Source/Core/HTTPHeaders.swift", "Tests/BaseTestCase.swift")
    # Protected is internal, seen through @testable; names in comments and strings add nothing
    assert g["Tests/ProtectedTests.swift"] == ("Source/Core/Protected.swift", "Tests/BaseTestCase.swift")


def test_private_top_level_names_are_not_edges():
    _f, g = _edges({**FILES, "Source/Core/Lock.swift": "func useLock(_ l: Lock) {}\n"})
    assert g["Source/Core/Lock.swift"] == ()


def test_no_package_swift_top_level_folders_are_modules():
    _f, g = _edges({
        "App/AppDelegate.swift": "import UIKit\nclass AppDelegate { let v = ViewModel() }\n",
        "App/ViewModel.swift": "final class ViewModel {}\n",
        "Kit/Net.swift": "public struct Client {}\nstruct Hidden {}\n",
        "App/Uses.swift": "import Kit\nlet c = Client(); let h = Hidden()\n",
    })
    assert g["App/AppDelegate.swift"] == ("App/ViewModel.swift",)
    assert g["App/Uses.swift"] == ("Kit/Net.swift",)
