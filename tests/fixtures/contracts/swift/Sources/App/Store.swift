/// A store of items.
@MainActor
public struct Store {
    public static let limit = 3
    public var name: String = ""
    package var tag: String = ""
    /// Get one item.
    public func get(_ key: String) -> String { key }
}

/// Open a store.
public func openStore() -> Store { Store() }
