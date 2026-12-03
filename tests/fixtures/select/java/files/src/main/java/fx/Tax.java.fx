package fx;

public final class Tax {
    public static final double RATE = 0.1;

    public static long tax(double x) {
        return Money.cents(x * RATE);
    }
}
