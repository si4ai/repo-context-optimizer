"""C# code contract (rco.lang.csharp.extract), card 1363."""
from rco import cli
from rco.core import fixture, imports
from rco.measure import metrics
from rco.lang.csharp.extract import CSharpExtractor
from rco.lang.engine import scan
from rco.measure.meter import changed_names, interface_changed, read_set
from rco.core.model import SourceFile, Tree, walk
from rco.core.output import Exit
from rco.core.render import _lines

SAMPLE = '''\
using System;
namespace Acme.Core
{
    /// <summary>A thing.</summary>
    [Serializable]
    public sealed class Widget<T> : Base, IWidget where T : class, new()
    {
        public const int Max = 5;
        public static readonly string Name = "w // not a comment";
        public int Count { get; private set; }
        public int Double => Count * 2;
        protected internal event EventHandler Changed;
        private protected int sealedOff;
        private int hidden;
        internal int inner;
        public Widget(int count) : base(count) { }
        public (int a, string b) Pair(int x) => (x, "");
        public static IEnumerable<T> Where<T>(IEnumerable<T> src, Func<T, bool> pred) where T : class { yield break; }
        public async Task<Dictionary<string, List<int>>> LoadAsync([NotNull] string path, int[] a = null) { }
        public static Widget<T> operator +(Widget<T> a, Widget<T> b) => a;
        public static implicit operator int(Widget<T> w) => 0;
        public T this[int i] { get { return default; } set { } }
        void IWidget.Explicit() { }
        public void Over(int x) { }
        public void Over(string x) { }
        public string Verb = @"a ""quoted"" } {";
        public enum Mode { A, B = 2, [Obsolete] C }
        public interface ICb { void On(); int Prop { get; } }
        public delegate void Handler<T>(T item, int n);
    }
    public record Person(string First, string Last) : Base;
    internal class Hidden { public void X() { } }
}
'''


def _flat(text, path="a/W.cs"):
    nodes = CSharpExtractor().extract(SourceFile(path, "0", text.encode()))
    return {key.split(":", 2)[2]: n for key, n in walk(Tree("m", "", (), tuple(nodes)))}, nodes


def _rendered(text):
    out: list[str] = []
    for n in _flat(text)[1]:
        _lines(n, 0, out)
    return [ln.strip() for ln in out]


LIB_V1 = "namespace P { public class A {\n  public int Calc(int a) { return a; }\n}}\n"

LIB_SIG = LIB_V1.replace("Calc(int a)", "Calc(int a, int b)")

LIB_BODY = LIB_V1.replace("return a;", "return a + 0;")

USE = "using P;\nnamespace Q { public class B { int G() { return new A().Calc(1); } } }\n"


def test_scanner_masks_verbatim_raw_strings_comments_and_preprocessor_lines():
    s = scan('class A { string s = @"a ""b"" { "; string t = """\n x { y\n """; /* { */\n#if X\n'
             'int n; }\n', "csharp")
    assert s.code.count("{") == 1 and s.code.count("}") == 1
    assert "#if" not in s.nc and "a " in s.nc


def test_signatures_follow_the_public_contract():
    out = _rendered(SAMPLE)
    text = "\n".join(out)
    assert out[0].startswith("module a/W.cs")
    assert "class Widget<T> : Base, IWidget where T : class, new()" in text
    assert "Max: int = 5" in out and 'Name: string = "w // not a comment"' in out
    assert "Count: int" in out and "Double: int" in out and "Changed: EventHandler" in out
    assert "constructor(int count)" in out
    assert "Pair(int x): (int a, string b)" in out
    assert "Where<T>(IEnumerable<T> src, Func<T, bool> pred): IEnumerable<T> where T : class" in out
    assert "LoadAsync(string path, int[] a = null): Task<Dictionary<string, List<int>>>" in out
    assert "operator +(Widget<T> a, Widget<T> b): Widget<T>" in out
    assert "operator int(Widget<T> w)" in text
    assert "this: [int i]: T" in out
    assert "enum Mode" in out and "A" in out and "C" in out
    assert "interface ICb" in out and "On(): void" in out and "Prop: int" in out
    assert "delegate Handler(T item, int n): void" in out
    assert "record Person(string First, string Last) : Base" in out
    for hidden in ("hidden", "inner", "sealedOff", "Explicit", "Hidden"):
        assert hidden not in text, hidden


def test_namespace_is_recorded_and_file_scoped_namespaces_work():
    _f, nodes = _flat("namespace A.B;\npublic class K { public void M() {} }\n")
    assert dict(nodes[0].attrs)["namespace"] == "A.B"
    assert "M(): void" in _rendered("namespace A.B;\npublic class K { public void M() {} }\n")


def test_overloads_render_one_line_each():
    over = [ln for ln in _rendered(SAMPLE) if ln.startswith("Over(")]
    assert over == ["Over(int x): void", "Over(string x): void"]


def test_extracting_is_deterministic_and_never_raises_on_odd_input():
    a, _ = _flat(SAMPLE)
    assert a == _flat(SAMPLE)[0]
    for odd in ("", "public class", "class A { void f( ", 'public class A { string s = @"x', "[[[ {{{",
                "public class A { /* open", "namespace", "public delegate", "public record R("):
        _flat(odd)


def test_a_signature_change_is_a_contract_change_and_a_body_change_is_not():
    p = "s/p/A.cs"
    assert interface_changed(p, LIB_V1.encode(), LIB_SIG.encode())
    assert not interface_changed(p, LIB_V1.encode(), LIB_BODY.encode())
    assert "Calc" in changed_names(p, LIB_V1.encode(), LIB_SIG.encode())


def test_read_set_adds_csharp_importers_only_when_the_signature_changed():
    files = {"s/p/A.cs": LIB_SIG.encode(), "s/q/B.cs": USE.encode()}
    graph = imports.file_graph(sorted(files), files)
    _c, _i, importers = read_set(["s/p/A.cs"], graph, ["s/p/A.cs"])
    assert importers == ["s/q/B.cs"]
    _c, _i, importers = read_set(["s/p/A.cs"], graph, [])
    assert importers == []


def test_measure_counts_a_signature_change_on_a_csharp_signature_change(tmp_path):
    repo, _base = fixture.make_repo(tmp_path / "r", {"s/p/A.cs": LIB_V1, "s/q/B.cs": USE,
                                                     "s/q/Other.cs": "namespace Q { public class Other {} }\n"})
    fixture.commit(repo, {"s/p/A.cs": LIB_SIG})
    head = fixture.git(repo, "rev-parse", "HEAD").strip()
    parent = fixture.git(repo, "rev-parse", "HEAD^").strip()
    pack = tmp_path / "map.json"
    assert cli.main(["map", head, "--repo", str(repo), "--format", "json", "--for", "s/p/A.cs",
                     "--out", str(pack)]) == Exit.OK
    name, count = metrics.counter()
    doc = metrics.write_metrics(repo, parent, head, 1, pack.read_text(), count, name)
    assert doc["without_rco"]["importer_files"] == 1
    assert doc["without_rco"]["tokens"] > 0


def test_verbatim_quotes_are_doubled_not_ended_and_w2_strings_are_masked():
    s = scan('class A { string s = @"x""{""y"; string t = $@"p\\q{r}"; string u = @$"a""b"; }\n', "csharp")
    body = s.code.replace("class A", "").replace("string", "")
    assert not any(ch in body for ch in "xypqrab"), body
    assert s.code.count("{") == 1 and s.code.count("}") == 1
    multi = scan('class A { string s = @"a""\n { } b"; }\n', "csharp")  # a doubled quote does not end it
    assert multi.code.count("{") == 1 and multi.code.count("}") == 1
    raw4 = scan('class A { string s = """"\n a """ { b \\\n """"; int n; }\n', "csharp")
    assert raw4.code.count("{") == 1 and "b" not in raw4.code and "int n;" in raw4.code


XML_DOC = '''\
namespace Acme
{
    /// <summary>
    /// A shape &amp; its <c>area</c>.
    /// </summary>
    /// <remarks>Never read.</remarks>
    public interface IShape
    {
        /// <summary>Get the area.</summary>
        /// <returns>The area.</returns>
        int Area();
        /// <inheritdoc/>
        int Id();
        // A plain comment.
        int Plain();
        /// <param name="x">The only thing documented.</param>
        void Take(int x);
    }
}
'''


def test_xml_doc_comments_read_as_their_summary_text():
    (mod,) = CSharpExtractor().extract(SourceFile("Shapes.cs", "0", XML_DOC.encode()))
    shape = mod.children[0]
    assert shape.doc == "A shape & its area."
    assert [(m.name, m.doc) for m in shape.children] == [
        ("Area", "Get the area."), ("Id", ""), ("Plain", "A plain comment."), ("Take", "The only thing documented.")]
