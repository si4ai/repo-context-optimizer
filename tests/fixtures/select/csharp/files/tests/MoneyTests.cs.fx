using Fx;

namespace Fx.Tests;

public static class MoneyTests
{
    public static bool Run() => Money.Cents(1.5) == 150;
}
