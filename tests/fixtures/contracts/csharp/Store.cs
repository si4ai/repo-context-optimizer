namespace Shop.Core;

/// <summary>A store of items.</summary>
public class Store
{
    public const int Limit = 3;
    public string Name { get; set; } = "";
    protected string Tag { get; set; } = "";
    /// <summary>Get one item.</summary>
    public string Get(string key) => key;
}
