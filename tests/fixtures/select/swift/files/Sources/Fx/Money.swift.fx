public enum Money {
    public static func cents(_ x: Double) -> Int { Int((x * 100).rounded()) }
}
