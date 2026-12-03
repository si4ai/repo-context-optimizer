package fx.report;

import fx.Tax;

public final class Report {
    public static String line(double x) {
        return "tax=" + Tax.tax(x);
    }
}
