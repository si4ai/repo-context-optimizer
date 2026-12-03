package fx.report

import fx.Tax

fun line(x: Double): String = "tax=" + Tax.tax(x)
