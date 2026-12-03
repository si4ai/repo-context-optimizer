package fx;

import fx.report.Report;

public final class ReportTest {
    public static void main(String[] args) {
        if (!(Report.line(10).equals("tax=100"))) throw new AssertionError("ReportTest");
    }
}
