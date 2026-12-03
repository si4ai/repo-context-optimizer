package fx;

public final class TaxTest {
    public static void main(String[] args) {
        if (!(Tax.tax(10) == 100)) throw new AssertionError("TaxTest");
    }
}
