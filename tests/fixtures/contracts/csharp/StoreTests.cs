using Shop.Core;

namespace Shop.Tests;

public class StoreTests
{
    public void GetReturnsKey() { new Store().Get("k"); }
}
