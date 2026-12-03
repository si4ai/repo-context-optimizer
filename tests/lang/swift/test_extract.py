"""Swift code contract (rco.lang.swift.extract) and its scanner (rco.lang.engine, lang swift), card 1367.

Fixtures are cut from Alamofire/Alamofire at d0c82bba2866cf4e62da6e7f49c2b7f0f050c9ca
(MIT license): Source/Core/HTTPMethod.swift, Source/Core/Request.swift,
Source/Core/AFError.swift, Source/Core/Session.swift, Source/Core/Response.swift
and Source/Features/Concurrency.swift, shortened where marked.
"""
from rco.core.model import Kind, SourceFile
from rco.core.render import _lines
from rco.lang.engine import scan
from rco.lang.swift.extract import SwiftExtractor

HTTP_METHOD = '''\
import Foundation

/// Type representing HTTP methods. Raw `String` value is stored and compared case-sensitively, so
/// `HTTPMethod.get != HTTPMethod(rawValue: "get")`.
///
/// See https://tools.ietf.org/html/rfc7231#section-4.3
public struct HTTPMethod: RawRepresentable, Equatable, Hashable, Sendable {
    /// `CONNECT` method.
    public static let connect = HTTPMethod(rawValue: "CONNECT")
    /// `GET` method.
    public static let get = HTTPMethod(rawValue: "GET")

    public let rawValue: String

    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}
'''

REQUEST = '''\
public class Request: @unchecked Sendable {
    public enum State {
        /// Initial state of the `Request`.
        case initialized
        case resumed

        /// Determines whether `self` can be transitioned to the provided `State`.
        func canTransitionTo(_ state: State) -> Bool {
            switch (self, state) {
            case (.initialized, _):
                true
            case (_, .initialized), (.cancelled, _), (.finished, _):
                false
            }
        }
    }

    /// `UUID` providing a unique identifier for the `Request`, used in the `Hashable` and `Equatable` conformances.
    public let id: UUID
    /// `EventMonitor` used for event callbacks.
    public var eventMonitor: (any EventMonitor)? {
        mutableState.read(\\.eventMonitor)
    }

    /// The `Request`'s delegate.
    public private(set) weak var delegate: (any RequestDelegate)?

    /// Type encapsulating all mutable state that may need to be accessed from anything other than the `underlyingQueue`.
    struct MutableState {
        var state: State = .initialized
    }

    fileprivate let hidden = 1
}

extension Request: Equatable {
    /// Returns whether two `Request` instances are equal.
    public static func ==(lhs: Request, rhs: Request) -> Bool {
        lhs.id == rhs.id
    }
}

/// Protocol abstraction for `Request`'s communication back to the `SessionDelegate`.
public protocol RequestDelegate: AnyObject, Sendable {
    /// `URLSessionConfiguration` used to create the underlying `URLSessionTask`s.
    var sessionConfiguration: URLSessionConfiguration { get }

    /// Notifies the delegate the `Request` has reached a point where it needs cleanup.
    func cleanup(after request: Request)
}
'''

AF_ERROR = '''\
public enum AFError: Error, Sendable {
    /// The underlying reason the `.multipartEncodingFailed` error occurred.
    public enum MultipartEncodingFailureReason: Sendable {
        /// The `fileURL` provided for reading an encodable body part isn't a file `URL`.
        case bodyPartURLInvalid(url: URL)
        /// Attempting to check the reachability of the `fileURL` provided threw an error.
        case bodyPartFileNotReachableWithError(atURL: URL, error: any Error)
    }
    case explicitlyCancelled
}
'''

SESSION = '''\
open class Session: @unchecked Sendable {
    /// Shared singleton instance used by all `AF.request` APIs. Cannot be modified.
    public static let `default` = Session()

    open func request(_ convertible: any URLConvertible,
                      method: HTTPMethod = .get,
                      parameters: Parameters? = nil,
                      encoding: any ParameterEncoding = URLEncoding.default,
                      headers: HTTPHeaders? = nil,
                      interceptor: (any RequestInterceptor)? = nil,
                      shouldAutomaticallyResume: Bool? = nil,
                      requestModifier: RequestModifier? = nil) -> DataRequest {
        let convertible = RequestConvertible(url: convertible,
                                             method: method)
        return request(convertible, interceptor: interceptor)
    }
}
'''

RESPONSE = '''\
extension DataResponse: CustomStringConvertible, CustomDebugStringConvertible {
    public var debugDescription: String {
        guard let urlRequest = request else { return "[Request]: None\\n[Result]: \\(result)" }

        let networkDuration = metrics.map { "\\($0.taskInterval.duration)s" } ?? "None"

        return """
        \\(requestDescription)
        [Network Duration]: \\(networkDuration)
        [Result]: \\(result)
        """
    }
}

public typealias AFDataResponse<Success> = DataResponse<Success, AFError>
'''

CONCURRENCY = '''\
#if canImport(_Concurrency)
import Foundation

@available(macOS 10.15, iOS 13, tvOS 13, watchOS 6, *)
public struct DataTask<Value>: Sendable where Value: Sendable {
    /// `DataResponse` produced by the `DataRequest` and its response handler.
    public var response: DataResponse<Value, AFError> {
        get async {
            await task.value
        }
    }

    /// Cancel the underlying `DataRequest` and `Task`.
    public func cancel() {
        task.cancel()
    }
}
#endif
'''


def _tree(text: str, path: str = "Source/Core/X.swift") -> list[str]:
    nodes = SwiftExtractor().extract(SourceFile(path, "b", text.encode()))
    out: list[str] = []
    for n in nodes:
        _lines(n, 0, out)
    return out


def _node(text: str):
    return SwiftExtractor().extract(SourceFile("a.swift", "b", text.encode()))[0]


def test_struct_with_static_lets_and_init():
    assert _tree(HTTP_METHOD) == [
        "module Source/Core/X.swift (swift)",
        "  struct HTTPMethod : RawRepresentable, Equatable, Hashable, Sendable",
        "    connect",
        "    get",
        "    rawValue: String",
        "    init(rawValue: String)",
    ]
    struct = _node(HTTP_METHOD).children[0]
    assert struct.doc.startswith("Type representing HTTP methods.")
    assert [c.kind for c in struct.children] == [Kind.CONSTANT, Kind.CONSTANT, Kind.FIELD, Kind.METHOD]
    assert struct.children[0].doc == "`CONNECT` method."


def test_public_members_extensions_protocols_and_bodies_dropped():
    assert _tree(REQUEST) == [
        "module Source/Core/X.swift (swift)",
        "  class Request : @unchecked Sendable",
        "    enum State",
        "      initialized",
        "      resumed",
        "    id: UUID",
        "    eventMonitor: (any EventMonitor)?",
        "    delegate: (any RequestDelegate)?",
        "  extension Request : Equatable",
        "    ==(lhs: Request, rhs: Request) -> Bool",
        "  protocol RequestDelegate : AnyObject, Sendable",
        "    sessionConfiguration: URLSessionConfiguration { get }",
        "    cleanup(after request: Request)",
    ]
    cls = _node(REQUEST).children[0]
    assert dict(cls.children[3].attrs).get("weak") == "1"
    eq = _node(REQUEST).children[1].children[0]
    assert eq.kind is Kind.METHOD and dict(eq.attrs).get("static") == "1"


def test_enum_cases_with_associated_values_and_nested_enum():
    assert _tree(AF_ERROR)[1:] == [
        "  enum AFError : Error, Sendable",
        "    enum MultipartEncodingFailureReason : Sendable",
        "      bodyPartURLInvalid: (url: URL)",
        "      bodyPartFileNotReachableWithError: (atURL: URL, error: any Error)",
        "    explicitlyCancelled",
    ]


def test_open_class_multiline_signature_and_backtick_name():
    lines = _tree(SESSION)
    assert lines[1] == "  class Session : @unchecked Sendable"
    assert lines[2] == "    default"
    # the eight-line parameter list joins into one line, cut at the shared signature limit
    assert lines[3].startswith("    request(_ convertible: any URLConvertible, method: HTTPMethod = .get, "
                               "parameters: Parameters? = nil, encoding: any ParameterEncoding")
    assert lines[3].endswith("...") and "let convertible" not in lines[3]
    assert len(lines) == 4


def test_interpolated_and_multiline_strings_hide_their_braces():
    assert _tree(RESPONSE)[1:] == [
        "  extension DataResponse : CustomStringConvertible, CustomDebugStringConvertible",
        "    debugDescription: String",
        "  typealias AFDataResponse<Success> = DataResponse<Success, AFError>",
    ]


def test_if_blocks_attributes_and_generic_where():
    assert _tree(CONCURRENCY)[1:] == [
        "  struct DataTask<Value>: Sendable where Value: Sendable",
        "    response: DataResponse<Value, AFError>",
        "    cancel()",
    ]
    assert _node(CONCURRENCY).children[0].children[1].doc == "Cancel the underlying `DataRequest` and `Task`."


def test_internal_and_private_names_are_not_shown_and_top_level_kinds():
    text = ("public func top(_ x: Int) async throws -> Int { x }\n"
            "public let limit = 5\n"
            "func internalOne() {}\n"
            "private struct Hidden { public func f() {} }\n"
            "public extension Array where Element == Int {\n    func sum() -> Int { 0 }\n}\n"
            "extension Int { func quiet() {} }\n"
            "public actor Store { public nonisolated func id() -> Int { 1 } }\n")
    kids = _node(text).children
    assert [(k.kind, k.name) for k in kids] == [
        (Kind.FUNCTION, "top"), (Kind.CONSTANT, "limit"), (Kind.CLASS, "Array"), (Kind.CLASS, "Store")]
    assert kids[0].sig == "(_ x: Int) async throws -> Int" and dict(kids[1].attrs)["value"] == "5"
    assert [c.name for c in kids[2].children] == ["sum"]  # a public extension makes its members public
    assert dict(kids[3].attrs)["kind"] == "actor"


def test_same_header_extensions_merge():
    text = "extension Session {\n    public func a() {}\n}\nextension Session {\n    public func b() {}\n}\n"
    kids = _node(text).children
    assert len(kids) == 1 and [c.name for c in kids[0].children] == ["a", "b"]


def test_unparsed_or_odd_input_still_gives_the_file():
    for text in ("", "}}}{", 'let s = "unterminated\n', "/* open comment", "#if os(iOS)\n"):
        n = _node(text)
        assert n.kind is Kind.SRCMODULE and n.path == "a.swift"


def test_scanner_masks_swift_comments_and_strings():
    text = ('let a = "x{\\(f("}"))y"\n'
            'let b = #"raw \\( { "#\n'
            'let c = """\n{ "" \n"""\n'
            "/* a /* nested */ { */ let d = `class`\n"
            "let e = 'c' { }\n")
    s = scan(text, "swift")
    assert len(s.code) == len(text) and s.code.count("\n") == text.count("\n")
    assert s.code.count("{") == 1 and s.code.count("}") == 1  # only the last line's braces are code
    assert "`_____`" in s.code  # a backtick name is an identifier, not a keyword
    assert s.nc.count("{") == 4  # strings stay in nc, comments do not
    assert len(s.comments) == 1
