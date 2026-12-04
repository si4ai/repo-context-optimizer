namespace Shop.Core;

/// <summary>A shape.</summary>
public interface IShape { int Area(); }

public enum Color { Red, Green }

public struct Point { public int X; public int Y; }

public record Pair(int First);
