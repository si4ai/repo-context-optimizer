using Fx.Reporting;

namespace Fx.Tests;

public static class ReportTests
{
    public static bool Run() => Report.Line(10) == "tax=100";
}
