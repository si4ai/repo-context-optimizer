package fx;

public final class Money {
    public static long cents(double x) {
        return Math.round(x * 100);
    }
}
