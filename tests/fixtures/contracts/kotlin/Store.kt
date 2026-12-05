package shop

const val LIMIT = 3

/** A store of items. */
class Store {
    val name: String = ""
    protected val tag: String = ""
    /** Get one item. */
    fun get(key: String): String = key
}

/** Open a store. */
fun open(): Store = Store()
