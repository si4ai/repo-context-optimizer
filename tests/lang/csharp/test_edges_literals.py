"""C# edges from a spelled-out Type.GetType and Assembly.Load (0.3.9 parity batch)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".cs")}


LIB = {"L/L.csproj": "<Project/>", "L/Plug.cs": "namespace Acme.Plug { public class Item<T> {} public class Other {} }\n",
       "Q/Core.csproj": "<Project><PropertyGroup><AssemblyName>Acme.Core</AssemblyName></PropertyGroup></Project>"}


def test_type_get_type_with_a_literal_name_is_an_edge_without_a_using():
    files = {**LIB, "A/Use.cs": 'class Use { void F() { var t = Type.GetType("Acme.Plug.Other, L"); } }\n'}
    assert _edges(files)["A/Use.cs"] == ("L/Plug.cs",)


def test_an_arity_suffix_and_a_nested_type_name_resolve_to_the_outer_type():
    files = {**LIB, "A/Use.cs": 'class Use { void F() { Type.GetType("Acme.Plug.Item`1"); Type.GetType("Acme.Plug.Other+Inner"); } }\n'}
    assert _edges(files)["A/Use.cs"] == ("L/Plug.cs",)


def test_assembly_load_with_a_literal_name_is_an_edge_to_that_project():
    files = {**LIB, "A/Use.cs": 'class Use { void F() { Assembly.Load("L"); Assembly.Load("Acme.Core, Version=1.0"); } }\n'}
    assert _edges(files)["A/Use.cs"] == ("L/L.csproj", "Q/Core.csproj")


def test_only_a_spelled_out_in_repo_name_is_read():
    cs = ('class Use { void F(string n) {\n'
          '  Type.GetType("Acme.Plug." + n); Type.GetType(n); Type.GetType($"Acme.Plug.{n}"); Type.GetType(@"Acme.Plug.Other");\n'
          '  Type.GetType("System.String"); Assembly.Load(n); Assembly.Load("Missing"); Assembly.LoadFrom("L");\n'
          '  // Type.GetType("Acme.Plug.Other")\n  var s = "Type.GetType(\\"Acme.Plug.Other\\")";\n} }\n')
    assert _edges({**LIB, "A/Use.cs": cs})["A/Use.cs"] == ()


def test_the_same_files_give_the_same_edges():
    files = {**LIB, "A/Use.cs": 'class Use { void F() { Type.GetType("Acme.Plug.Other"); Assembly.Load("L"); } }\n'}
    assert _edges(files) == _edges(files)
