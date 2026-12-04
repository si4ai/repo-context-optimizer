@testable import App
final class StoreTests {
    func testGet() { _ = openStore().get("k") }
}
