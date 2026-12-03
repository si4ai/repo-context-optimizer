package fx

import fx.report.line

fun main() {
    check(line(10.0) == "tax=100") { "ReportTest" }
}
