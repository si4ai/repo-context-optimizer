import XCTest
@testable import Fx

final class UnitsTests: XCTestCase {
    func testKm() { XCTAssertEqual(km(1500), 1.5) }
}
