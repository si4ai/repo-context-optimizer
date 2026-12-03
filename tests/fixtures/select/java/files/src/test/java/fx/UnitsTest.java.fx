package fx;

public final class UnitsTest {
    public static void main(String[] args) {
        if (!(Units.km(1500) == 1.5)) throw new AssertionError("UnitsTest");
    }
}
