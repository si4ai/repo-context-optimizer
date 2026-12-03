package fx;

public final class MoneyTest {
    public static void main(String[] args) {
        if (!(Money.cents(1.5) == 150)) throw new AssertionError("MoneyTest");
    }
}
