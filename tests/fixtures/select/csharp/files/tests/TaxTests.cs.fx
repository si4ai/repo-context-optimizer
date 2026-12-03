using Fx;

namespace Fx.Tests;

public static class TaxTests
{
    public static bool Run() => Tax.Of(10) == 100;
}
