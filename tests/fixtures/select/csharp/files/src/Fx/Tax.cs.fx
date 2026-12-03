namespace Fx;

public static class Tax
{
    public const double Rate = 0.1;

    public static long Of(double x) => Money.Cents(x * Rate);
}
