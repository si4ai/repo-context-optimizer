package fx

fun main() {
    check(Money.cents(1.5) == 150L) { "MoneyTest" }
}
