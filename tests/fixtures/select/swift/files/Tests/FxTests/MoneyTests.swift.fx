import XCTest
@testable import Fx

final class MoneyTests: XCTestCase {
    func testCents() { XCTAssertEqual(Money.cents(1.5), 150) }
}
