public enum Tax {
    public static let rate = 0.1

    public static func of(_ x: Double) -> Int { Money.cents(x * rate) }
}
