"""Kotlin code contract (rco.lang.kotlin.extract), card 1364."""
from rco import cli
from rco.core import fixture, imports
from rco.measure import metrics
from rco.lang.engine import scan
from rco.lang.kotlin.extract import KotlinExtractor
from rco.measure.meter import changed_names, interface_changed, read_set
from rco.core.model import SourceFile, Tree, walk
from rco.core.output import Exit
from rco.core.render import _lines

SAMPLE = '''\
@file:JvmName("Util")
package a.b

import a.c.D as E
import a.*

/** A thing. */
@Serializable
data class Thing<T : Any>(val x: Int, private val y: String = "a${f("}")}") : Base(), I<T> where T : Foo {
    constructor(z: Int) : this(z, "")
    val size: Int get() = 1
    var name: String = "n"
        private set
    private val hidden = 1
    internal fun inner() {}
    fun <R> map(f: (T) -> R): List<R> = items.map(f)
        .filter { it != null }
    suspend fun load(path: String): Result<Unit> {
        val q = """x { """
        return Result.success(Unit)
    }
    companion object {
        const val MAX = 5
        fun of(x: Int) = Thing<Int>(x)
    }
    enum class Mode { A, B(1) { override fun f() {} }, C; fun g() {} }
    interface Cb { fun on(); val p: Int }
}

sealed interface Shape
object Registry { val all = mutableListOf<Int>() }
fun String.shout(): String = uppercase() + "!"
val String.len: Int get() = length
inline fun <reified T> Any.cast(): T = this as T
typealias Handler = (Int) -> Unit
fun interface Runner { fun run() }
private fun hidden() {}
const val VERSION = "1.0"
val lazyVal by lazy { 1 }
fun `backtick name`(a: Int) {}
'''


def _flat(text, path="a/T.kt"):
    nodes = KotlinExtractor().extract(SourceFile(path, "0", text.encode()))
    return {key.split(":", 2)[2]: n for key, n in walk(Tree("m", "", (), tuple(nodes)))}, nodes


def _rendered(text):
    out: list[str] = []
    for n in _flat(text)[1]:
        _lines(n, 0, out)
    return [ln.strip() for ln in out]


LIB_V1 = "package p\nclass A {\n  fun calc(a: Int): Int = a\n}\n"

LIB_SIG = LIB_V1.replace("calc(a: Int)", "calc(a: Int, b: Int)")

LIB_BODY = LIB_V1.replace("= a", "= a + 0")

USE = "package q\nimport p.A\nclass B { fun g() = A().calc(1) }\n"


def test_scanner_masks_templates_raw_strings_nested_comments_and_backticks():
    s = scan('val a = "x ${f("}")} {"; val r = """y { ${z} """; /* a /* b */ { */ fun `n {b}`() {}\n', "kotlin")
    assert s.code.count("{") == 1 and s.code.count("}") == 1
    assert "`_____`" in s.code and "x " in s.nc


def test_signatures_follow_the_public_contract():
    out = _rendered(SAMPLE)
    text = "\n".join(out)
    assert out[0].startswith("module a/T.kt")
    assert "class Thing<T : Any>(val x: Int, private val y: String = \"a${f(\"}\")}\") : Base(), I<T> where T : Foo" in out
    assert "constructor(z: Int)" in out
    assert "size: Int" in out and "name: String" in out
    assert "map<R>(f: (T) -> R): List<R>" in out
    assert "load(path: String): Result<Unit>" in out
    assert "MAX = 5" in out and "of(x: Int)" in out
    assert "enum Mode" in out and "A" in out and "C" in out and "g()" in out
    assert "interface Cb" in out and "on()" in out and "p: Int" in out
    assert "interface Shape" in out and "object Registry" in out
    assert "String.shout(): String" in out and "String.len: Int" in out
    assert "Any.cast<reified T>(): T" in out
    assert "typealias Handler = (Int) -> Unit" in out
    assert "VERSION = \"1.0\"" in out and "lazyVal" in out and "backtick name(a: Int)" in out
    for hidden in ("hidden", "inner"):
        assert hidden not in text, hidden


def test_package_line_is_recorded_and_file_annotations_are_skipped():
    _f, nodes = _flat(SAMPLE)
    assert dict(nodes[0].attrs)["package"] == "a.b"


def test_expression_bodies_and_accessors_end_at_the_next_declaration():
    out = _rendered("package p\nfun a() = listOf(1)\n    .map { it }\nval b: Int\n    get() = 1\n"
                    "    private set\nfun c(): String { return \"\" }\nvar d = 1\n")
    assert out[1:] == ["a()", "b: Int", "c(): String", "d"]


def test_extracting_is_deterministic_and_never_raises_on_odd_input():
    a, _ = _flat(SAMPLE)
    assert a == _flat(SAMPLE)[0]
    for odd in ("", "class", "class A(", "fun f(", 'val s = "x', "@@@ {{{", "/* open", "fun interface",
                "enum class E { A(", "val (a, b) = 1 to 2", "companion object"):
        _flat(odd)


def test_a_signature_change_is_a_contract_change_and_a_body_change_is_not():
    p = "s/p/A.kt"
    assert interface_changed(p, LIB_V1.encode(), LIB_SIG.encode())
    assert not interface_changed(p, LIB_V1.encode(), LIB_BODY.encode())
    assert "calc" in changed_names(p, LIB_V1.encode(), LIB_SIG.encode())


def test_read_set_adds_kotlin_importers_only_when_the_signature_changed():
    files = {"s/p/A.kt": LIB_SIG.encode(), "s/q/B.kt": USE.encode()}
    graph = imports.file_graph(sorted(files), files)
    _c, _i, importers = read_set(["s/p/A.kt"], graph, ["s/p/A.kt"])
    assert importers == ["s/q/B.kt"]
    _c, _i, importers = read_set(["s/p/A.kt"], graph, [])
    assert importers == []


def test_measure_counts_a_signature_change_on_a_kotlin_signature_change(tmp_path):
    repo, _base = fixture.make_repo(tmp_path / "r", {"s/p/A.kt": LIB_V1, "s/q/B.kt": USE,
                                                     "s/q/Other.kt": "package q\nclass Other\n"})
    fixture.commit(repo, {"s/p/A.kt": LIB_SIG})
    head = fixture.git(repo, "rev-parse", "HEAD").strip()
    parent = fixture.git(repo, "rev-parse", "HEAD^").strip()
    pack = tmp_path / "map.json"
    assert cli.main(["map", head, "--repo", str(repo), "--format", "json", "--for", "s/p/A.kt",
                     "--out", str(pack)]) == Exit.OK
    name, count = metrics.counter()
    doc = metrics.write_metrics(repo, parent, head, 1, pack.read_text(), count, name)
    assert doc["without_rco"]["importer_files"] == 1
    assert doc["without_rco"]["tokens"] > 0


def test_top_level_functions_are_functions_and_members_are_methods():
    """Card 1458: a top-level `fun` (an extension too) is kind function, a member stays method."""
    flat, _ = _flat("package p\nfun top(a: Int): Int = a\nfun String.shout() = this\n"
                    "class K {\n    fun m() {}\n    constructor(x: Int)\n}\n")
    assert flat["top"].kind.value == "function"
    assert flat["String.shout"].kind.value == "function"
    assert flat["K.m"].kind.value == "method"
    assert flat["K.constructor"].kind.value == "method"


def test_primary_constructor_properties_are_fields():
    src = ('data class User(val id: Long, var name: String = "x", private val secret: String,\n'
           "    val tags: Map<String, List<Int>>, plain: Int) {\n    val extra: Int = 1\n}\n"
           "class Box<T> private constructor(val item: T)\nclass Empty\n")
    kids = {n.name: [(c.name, c.sig, dict(c.attrs)) for c in n.children]
            for n in KotlinExtractor().extract(SourceFile("a.kt", "0", src.encode()))[0].children}
    assert kids["User"] == [("id", "Long", {}), ("name", "String", {"var": "1"}),
                            ("tags", "Map<String, List<Int>>", {}), ("extra", "Int", {})]
    assert kids["Box"] == [("item", "T", {})] and kids["Empty"] == []
