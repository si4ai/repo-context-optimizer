"""Go code contract (rco.lang.go.extract)."""
from pathlib import Path

from rco.lang.go.extract import GoExtractor
from rco.core.model import Kind, SourceFile, Tree, walk

HERE = Path(__file__).resolve().parents[2]

FIX = HERE / "fixtures" / "polyglot_basic"


def _nodes(ex, path, text):
    return ex.extract(SourceFile(path, "0", text.encode()))


def _flat(nodes):
    t = Tree("m", "", (), tuple(nodes))
    return {key.split(":", 2)[2]: n for key, n in walk(t)}


def _fix(rel):
    return (FIX / rel).read_text()


def test_go_exported_only_and_methods_on_types():
    flat = _flat(_nodes(GoExtractor(), "svc/server.go", _fix("svc/server.go")))
    top = flat["svc/server.go"]
    assert dict(top.attrs) == {"lang": "go", "package": "svc"}
    assert top.doc == "Package svc serves the jobs API."
    assert flat["New"].sig == "(addr string) *Server"
    assert flat["Server.Start"].sig == "(ctx Context, port int) (err error)"
    assert flat["Server.Start"].doc == "Start listens on Addr."
    assert "Server.stop" not in flat and "internal" not in flat
    assert flat["Server.Addr"].sig == "string"
    assert "Server.mux" not in flat
    assert dict(flat["Server.Logger"].attrs) == {"embedded": "1"}
    assert flat["Handler.Serve"].kind is Kind.METHOD
    assert "Handler.name" not in flat
    assert dict(flat["ModeFast"].attrs)["value"] == '"fast"'
    assert "modeSlow" not in flat
    assert dict(flat["DefaultName"].attrs) == {"value": '"svc"', "var": "1"}
    assert dict(flat["ID"].attrs)["kind"] == "alias"


def test_a_const_spec_without_type_or_value_repeats_the_one_before():
    src = ("package p\n\ntype E int\n\nconst (\n\tA E = iota\n\tB\n\tc\n\tD\n)\n\n"
           "const (\n\tX int = 1\n\tY\n\tZ string = \"z\"\n\tW\n)\n")
    flat = {n.name: n for n in _nodes(GoExtractor(), "p/e.go", src)[0].children if n.kind is Kind.CONSTANT}
    assert [(k, flat[k].sig) for k in ("A", "B", "D", "X", "Y", "Z", "W")] == [
        ("A", "E"), ("B", "E"), ("D", "E"), ("X", "int"), ("Y", "int"), ("Z", "string"), ("W", "string")]
    assert dict(flat["Y"].attrs) == {"value": "1"} and "c" not in flat
