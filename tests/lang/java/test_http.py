"""Spring Web routes (rco.lang.java.http)."""
from rco.core.model import Kind, SourceFile
from rco.lang.java.http import JavaHttpExtractor, KotlinHttpExtractor

JAVA_EX = JavaHttpExtractor()
KT_EX = KotlinHttpExtractor()

JAVA = """\
@RestController
@RequestMapping("/users")
class Users {
    @GetMapping
    Object list() { return null; }

    @GetMapping("/{id}")
    Object get() { return null; }

    @PostMapping
    void create() {}

    @DeleteMapping("/{id}")
    void delete() {}

    @RequestMapping(value = "/search", method = RequestMethod.GET)
    void search() {}
}

@RestController
class Health {
    @GetMapping("/health")
    String health() { return "ok"; }
}
"""

KOTLIN = """\
@RestController
@RequestMapping("/users")
class Users {
    @GetMapping
    fun list() = listOf<String>()

    @GetMapping("/{id}")
    fun get() = ""

    @PostMapping
    fun create() {}
}

@GetMapping("/ready")
fun ready() = "ok"
"""


def test_java_class_prefix_and_method_mappings():
    names = [n.name for n in JAVA_EX.extract(SourceFile("Users.java", "0", JAVA.encode()))]
    assert names == [
        "GET /users", "GET /users/{id}", "POST /users",
        "DELETE /users/{id}", "GET /users/search", "GET /health",
    ]
    assert all(n.kind is Kind.ROUTE for n in JAVA_EX.extract(SourceFile("Users.java", "0", JAVA.encode())))


def test_kotlin_class_prefix_and_top_level_mapping():
    names = [n.name for n in KT_EX.extract(SourceFile("Users.kt", "0", KOTLIN.encode()))]
    assert names == ["GET /users", "GET /users/{id}", "POST /users", "GET /ready"]


def test_a_file_without_mappings_is_empty():
    assert JAVA_EX.extract(SourceFile("A.java", "0", b"class A { void f() {} }\n")) == []
    assert JAVA_EX.claims("A.java") and KT_EX.claims("A.kt") and not JAVA_EX.claims("A.kt")
