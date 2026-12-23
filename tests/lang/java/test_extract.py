"""Java code contract (rco.lang.java.extract), card 1362."""
from rco import cli
from rco.core import fixture, imports
from rco.measure import metrics
from rco.lang.engine import scan
from rco.lang.java.extract import JavaExtractor
from rco.measure.meter import changed_names, interface_changed, public_contract, read_set
from rco.core.model import Kind, SourceFile, Tree, walk
from rco.core.output import Exit
from rco.core.render import _lines

SAMPLE = '''\
package a.b;

import static x.Y.z;

/** Doc line. */
@Deprecated
public final class K<T> implements Runnable {
  public static final int MAX = 5, MIN = -1;
  public static final String S = "hi // not a comment";
  protected int count;
  private int hidden;
  int pkg;
  @Nullable public String[] names, other;
  public int a[], b;
  public K() {}
  /** Get one. */
  protected <U> U get(@Nullable final U u, int... xs) throws E { return u; }
  public void over(int x) {}
  public void over(String x) {}
  void pkgm() {}
  public enum Color { RED, GREEN("g") { void f() {} }; public int code() { return 1; } }
  public interface Cb { void on(); default int d() { return 1; } int LIM = 3; }
  public record P(int x, String y) implements Q { public P { } public int sum() { return x; } }
  public @interface Tagged { String v() default "a"; }
  static { int q = 1; }
  public String block = """
      public void notAMethod() { }
      """;
  public abstract static class Inner { public abstract void run(); }
}
class Hidden { public void x() {} }
'''


def _flat(text, path="a/b/K.java"):
    nodes = JavaExtractor().extract(SourceFile(path, "0", text.encode()))
    return {key.split(":", 2)[2]: n for key, n in walk(Tree("m", "", (), tuple(nodes)))}, nodes


LIB_V1 = "package p;\npublic class A {\n  public int calc(int a) { return a; }\n  public int calc(String s) { return 1; }\n}\n"

LIB_SIG = LIB_V1.replace("calc(int a)", "calc(int a, int b)")

LIB_BODY = LIB_V1.replace("return a;", "return a + 0;")

USE = "package q;\nimport p.A;\npublic class B { int g() { return new A().calc(1); } }\n"


def test_scanner_masks_comments_strings_chars_and_text_blocks():
    s = scan('class A { String s = "a // b"; char c = \'"\'; String t = """\n x { y \\""" z\n """; '
             '/* { */ int n; }\n', "java")
    assert s.code.count("{") == 1 and s.code.count("}") == 1
    assert s.depth_at(len(s.code) - 2) == 1
    assert "a // b" in s.nc and "a // b" not in s.code


def test_signatures_follow_the_public_contract():
    flat, nodes = _flat(SAMPLE)
    top = nodes[0]
    assert top.kind is Kind.SRCMODULE
    assert dict(top.attrs) == {"lang": "java", "package": "a.b", "hidden_types": "Hidden"}  # card 1563
    k = flat["K"]
    assert k.sig == "<T> implements Runnable" and k.doc == "Doc line."
    assert dict(k.attrs) == {"kind": "class", "final": "1", "decorators": "Deprecated"}  # card 1623
    assert flat["K.MAX"].kind is Kind.CONSTANT and dict(flat["K.MAX"].attrs)["value"] == "5"
    assert dict(flat["K.MIN"].attrs)["value"] == "-1"
    assert dict(flat["K.S"].attrs)["value"] == '"hi // not a comment"'
    assert flat["K.count"].kind is Kind.FIELD and flat["K.count"].sig == "int"
    assert flat["K.names"].sig == "String[]" and flat["K.a"].sig == "int[]" and flat["K.b"].sig == "int"
    assert not {"K.hidden", "K.pkg", "K.pkgm", "Hidden"} & set(flat)
    assert flat["K.constructor"].kind is Kind.METHOD
    assert flat["K.get"].sig == "<U>(U u, int... xs): U throws E"
    assert flat["K.get"].doc == "Get one."
    assert {"K.Color", "K.Color.RED", "K.Color.GREEN", "K.Color.code"} <= set(flat)
    assert "K.Color.f" not in flat
    assert flat["K.Cb.on"].sig == "(): void" and dict(flat["K.Cb.d"].attrs) == {"default": "1"}
    assert flat["K.Cb.LIM"].kind is Kind.CONSTANT  # interface fields are constants
    assert flat["K.P"].sig == "(int x, String y) implements Q"
    assert "K.P.sum" in flat and "K.q" not in flat
    assert flat["K.Tagged.v"].sig == '(): String default "a"'
    assert dict(flat["K.Inner"].attrs) == {"abstract": "1", "kind": "class", "static": "1"}
    assert "K.notAMethod" not in flat and flat["K.block"].kind is Kind.FIELD


def test_overloads_keep_one_node_each_and_render_without_a_keyword():
    _flat_, nodes = _flat(SAMPLE)
    out: list[str] = []
    for n in nodes:
        _lines(n, 0, out)
    over = [ln.strip() for ln in out if ln.strip().startswith("over(")]
    assert over == ["over(int x): void", "over(String x): void"]


def test_extracting_is_deterministic_and_never_raises_on_odd_input():
    a, _ = _flat(SAMPLE)
    b, _ = _flat(SAMPLE)
    assert a == b
    for odd in ("", "public class", "class A { void f( ", "public class A { String s = \"x", "@@@ {{{",
                "public class A { /* open"):
        _flat(odd)


def test_affected_selects_the_test_of_a_default_package_class_in_another_root(tmp_path):
    from rco.ci.affected import affected
    repo, s1 = fixture.make_repo(tmp_path / "r", {
        "m/src/main/java/CalcOne.java": "public class CalcOne { public int add(int a) { return a; } }\n",
        "m/src/test/java/CalcOneTest.java": "class CalcOneTest { void t() { new CalcOne().add(1); } }\n",
        "m/src/test/java/OtherTest.java": "class OtherTest { }\n"})
    s2 = fixture.commit(repo, {"m/src/main/java/CalcOne.java":
                               "public class CalcOne { public int add(int a, int b) { return a; } }\n"})
    r = affected(repo, s1, s2)
    assert r.tests == ("m/src/test/java/CalcOneTest.java",) and not r.run_all


def test_an_overload_signature_change_is_a_contract_change_and_a_body_change_is_not():
    p = "s/p/A.java"
    assert interface_changed(p, LIB_V1.encode(), LIB_SIG.encode())
    assert not interface_changed(p, LIB_V1.encode(), LIB_BODY.encode())
    assert "calc" in changed_names(p, LIB_V1.encode(), LIB_SIG.encode())
    # the changed overload is not the last one: it must still be noticed
    first_of_two = LIB_V1.replace("calc(String s)", "calc(Object s)")
    assert "calc" in changed_names(p, LIB_V1.encode(), first_of_two.encode())
    assert public_contract(p, LIB_V1.encode())


def test_read_set_adds_java_importers_only_when_the_signature_changed():
    files = {"s/p/A.java": LIB_SIG.encode(), "s/q/B.java": USE.encode()}
    graph = imports.file_graph(sorted(files), files)
    _c, _i, importers = read_set(["s/p/A.java"], graph, ["s/p/A.java"])
    assert importers == ["s/q/B.java"]
    _c, _i, importers = read_set(["s/p/A.java"], graph, [])
    assert importers == []


def test_measure_counts_a_signature_change_on_a_java_signature_change(tmp_path):
    repo, _base = fixture.make_repo(tmp_path / "r", {"s/p/A.java": LIB_V1, "s/q/B.java": USE,
                                                     "s/q/Other.java": "package q;\npublic class Other {}\n"})
    fixture.commit(repo, {"s/p/A.java": LIB_SIG})
    head = fixture.git(repo, "rev-parse", "HEAD").strip()
    parent = fixture.git(repo, "rev-parse", "HEAD^").strip()
    pack = tmp_path / "map.json"
    assert cli.main(["map", head, "--repo", str(repo), "--format", "json", "--for", "s/p/A.java",
                     "--out", str(pack)]) == Exit.OK
    name, count = metrics.counter()
    doc = metrics.write_metrics(repo, parent, head, 1, pack.read_text(), count, name)
    assert doc["without_rco"]["importer_files"] == 1
    assert doc["without_rco"]["tokens"] > 0


def test_removed_java_file_names_its_package_private_types(tmp_path):
    """Card 1563: a removed file whose types are package-private still says which types it held."""
    from rco.core import diff
    files = {"p/Hidden.java": "package p;\n\nfinal class Hidden {\n}\n\nclass Other {\n}\n",
             "p/Api.java": "package p;\n\npublic class Api {\n}\n"}
    repo, a = fixture.make_repo(tmp_path / "r", files)
    fixture.git(repo, "rm", "-q", "p/Hidden.java")
    fixture.git(repo, "commit", "-q", "-m", "drop Hidden")
    rep = diff.diff(repo, a, "HEAD")
    gone = [c for c in rep.changes if c.op == "removed" and c.kind == "srcmodule"]
    assert [c.path for c in gone] == ["p/Hidden.java"]
    assert "\"hidden_types\":\"Hidden,Other\"" in gone[0].before
    api = [c for c in rep.changes if c.path == "p/Api.java"]
    assert api == []
