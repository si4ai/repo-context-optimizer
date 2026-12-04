package shop

/** A shape. */
interface Shape { fun area(): Int }

enum class Color { RED, GREEN }

data class Point(val x: Int, val y: Int)

typealias Id = String
