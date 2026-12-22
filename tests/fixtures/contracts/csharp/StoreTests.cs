using Shop.Core;

namespace Shop.Tests;

public class StoreTests
{
    [Fact]
    public void GetReturnsKey() { new Store().Get("k"); }
}
