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


KIND_IMPORTS = {
    "Package.swift": ('// swift-tools-version: 5.9\nimport PackageDescription\n'
                      'let package = Package(name: "P", targets: [\n'
                      '    .target(name: "App", dependencies: ["Shared"]), .target(name: "Shared")])\n'),
    "Sources/App/Base64.swift": ("import struct Foundation.Data\nimport class Foundation.NSObject\n"
                                 "@_implementationOnly import func Foundation.exit\n\n"
                                 "public enum Base64 { public static func encode(_ d: Data) -> String { \"\" } }\n"),
    "Sources/App/Other.swift": "import Foundation\n\npublic struct Other { public let url: URL }\n",
    "Sources/App/Uses.swift": "func h() -> String { Base64.encode(Data()) }\n",
    "Sources/App/Access.swift": ("internal import Foundation\npublic import Shared\n\n"
                                   "func f() -> Thing { Thing() }\n"),
    "Sources/App/Pkg.swift": "package import Shared\nfunc p() -> Thing { Thing() }\n",
    "Sources/App/Private.swift": "private import Shared\nfunc q() -> Thing { Thing() }\n",
    "Sources/App/Hidden.swift": "public import Shared\nfunc r() -> Secret { Secret() }\n",
    "Sources/App/Plain.swift": "import Shared\n\nfunc g() -> Thing { Thing() }\n",
    "Sources/Shared/Thing.swift": "public struct Thing { public init() {} }\nstruct Secret {}\n",
}


def test_kind_import_declares_nothing():
    facts, g = _edges(KIND_IMPORTS)
    app = facts.swift_names["Sources/App"]
    assert app["Base64"] == ("Sources/App/Base64.swift",)
    assert not {"Foundation", "Data", "NSObject", "exit"} & app.keys()
    # Foundation is not in the repo: `import Foundation` and the name Foundation add no edge
    assert g["Sources/App/Other.swift"] == ()
    assert g["Sources/App/Base64.swift"] == ()
    assert g["Sources/App/Uses.swift"] == ("Sources/App/Base64.swift",)


def test_access_level_import_sees_public_names_only():
    _f, g = _edges(KIND_IMPORTS)
    for p in ("Access", "Pkg", "Private", "Plain"):
        assert g[f"Sources/App/{p}.swift"] == ("Sources/Shared/Thing.swift",), p
    # the access word on an import does not make internal names visible
    assert g["Sources/App/Hidden.swift"] == ()


def test_a_name_used_only_in_a_string_interpolation_is_an_edge():
    # card 1425: Report called Tax only inside "\(...)", and the scan blanks string text
    files = {"Package.swift": ('let package = Package(name: "Fx", targets: [\n'
                               '    .target(name: "Fx"),\n    .target(name: "Report", dependencies: ["Fx"]),\n])\n'),
             "Sources/Fx/Tax.swift": "public enum Tax {\n    public static func of(_ x: Double) -> Int { 1 }\n}\n",
             "Sources/Report/Report.swift": 'import Fx\n\npublic func line(_ x: Double) -> String { "tax=\\(Tax.of(x))" }\n',
             "Sources/Report/Plain.swift": 'public let label = "Tax is text here, not code"\n'}
    _f, g = _edges(files)
    assert "Sources/Fx/Tax.swift" in g["Sources/Report/Report.swift"]
    assert g["Sources/Report/Plain.swift"] == ()
