import XCTest
@testable import Fx

final class TaxTests: XCTestCase {
    func testOf() { XCTAssertEqual(Tax.of(10), 100) }
}
