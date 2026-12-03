package fx

import kotlin.math.roundToLong

object Money {
    fun cents(x: Double): Long = (x * 100).roundToLong()
}
