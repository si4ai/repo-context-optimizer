namespace Fx;

public static class Money
{
    public static long Cents(double x) => (long)System.Math.Round(x * 100);
}
