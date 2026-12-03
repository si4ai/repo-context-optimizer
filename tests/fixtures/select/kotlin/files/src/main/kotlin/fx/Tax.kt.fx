package fx

object Tax {
    const val RATE = 0.1

    fun tax(x: Double): Long = Money.cents(x * RATE)
}
