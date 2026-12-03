package fx

fun main() {
    check(Tax.tax(10.0) == 100L) { "TaxTest" }
}
