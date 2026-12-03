using Fx;

namespace Fx.Reporting;

public static class Report
{
    public static string Line(double x) => "tax=" + Tax.Of(x);
}
