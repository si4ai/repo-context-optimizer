"""picocli commands and flags (rco.lang.java.cli)."""
from rco.core.model import Kind, SourceFile
from rco.lang.java.cli import JavaCliExtractor, KotlinCliExtractor

JAVA_EX = JavaCliExtractor()
KT_EX = KotlinCliExtractor()

JAVA = """\
@Command(name = "shop", description = "The shop.", subcommands = {Serve.class})
class Shop implements Runnable {
    @Option(names = {"-y", "--yes"}, description = "skip prompts")
    boolean yes;

    @Command(name = "status")
    void status(@Option(names = "--verbose") boolean verbose) {}

    public void run() {}
}

@Command(name = "serve", description = "Serve the shop.")
class Serve implements Runnable {
    @Option(names = {"-p", "--port"})
    int port;

    @Parameters(paramLabel = "src")
    String src;

    public void run() {}
}
"""

KOTLIN = """\
@Command(name = "shop", description = "The shop.")
class Shop {
    @Option(names = ["-y", "--yes"])
    var yes: Boolean = false

    @Command(name = "serve", description = "Serve the shop.")
    fun serve(@Option(names = ["-p", "--port"]) port: Int) {}
}
"""


def test_java_command_class_and_subcommand():
    by = {n.name: n for n in JAVA_EX.extract(SourceFile("Shop.java", "0", JAVA.encode()))}
    assert set(by) == {"shop", "shop status", "shop serve"}
    assert by["shop"].kind is Kind.COMMAND and by["shop"].doc == "The shop."
    assert [(f.name, dict(f.attrs), f.doc) for f in by["shop"].children] == [
        ("--yes", {"short": "-y"}, "skip prompts")]
    assert by["shop serve"].doc == "Serve the shop."
    assert [(f.name, dict(f.attrs)) for f in by["shop serve"].children] == [
        ("--port", {"short": "-p"}), ("src", {})]
    assert [f.name for f in by["shop status"].children] == ["--verbose"]


def test_kotlin_command_class_and_method():
    by = {n.name: n for n in KT_EX.extract(SourceFile("Shop.kt", "0", KOTLIN.encode()))}
    assert set(by) == {"shop", "shop serve"}
    assert by["shop"].doc == "The shop."
    assert [f.name for f in by["shop"].children] == ["--yes"]
    assert dict(by["shop"].children[0].attrs) == {"short": "-y"}
    assert by["shop serve"].doc == "Serve the shop."
    assert [(f.name, dict(f.attrs)) for f in by["shop serve"].children] == [
        ("--port", {"short": "-p"})]


def test_a_file_without_picocli_is_empty():
    assert JAVA_EX.extract(SourceFile("A.java", "0", b"class A { void f() {} }\n")) == []
    assert JAVA_EX.claims("A.java") and KT_EX.claims("A.kt") and not JAVA_EX.claims("A.kt") and not KT_EX.claims("A.java")
