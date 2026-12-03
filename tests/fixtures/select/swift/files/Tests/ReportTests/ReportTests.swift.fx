import XCTest
@testable import Report

final class ReportTests: XCTestCase {
    func testLine() { XCTAssertEqual(line(10), "tax=100") }
}
