"""C# import edges (rco.lang.csharp.edges), card 1363."""
from rco.core import imports
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".cs")}


def test_using_maps_a_namespace_to_the_files_declaring_the_types_the_file_names():
    g = _edges({
        "Src/Util/Strings.cs": "namespace Acme.Util { public class Strings {} }\n",
        "Src/Util/Unused.cs": "namespace Acme.Util { public class Unused {} }\n",
        "Src/App/Main.cs": "using Acme.Util;\nnamespace Acme.App { class Main { Strings s; } }\n",
    })
    assert g["Src/App/Main.cs"] == ("Src/Util/Strings.cs",)


def test_own_namespace_and_parent_namespaces_need_no_using_and_comments_do_not_count():
    g = _edges({
        "a/Local.cs": "namespace Acme.App { public class Local {} }\n",
        "a/Parent.cs": "namespace Acme { public class Parent {} }\n",
        "a/Other.cs": "namespace Acme.Other { public class Other {} }\n",
        "a/Main.cs": "namespace Acme.App { class Main { Local l; Parent p; } } // Other\n",
    })
    assert g["a/Main.cs"] == ("a/Local.cs", "a/Parent.cs")


def test_file_scoped_global_static_and_alias_usings():
    g = _edges({
        "l/Strings.cs": "namespace Acme.Util;\npublic static class Strings { public static void F() {} }\n",
        "l/Wrap.cs": "namespace Acme.Wrap;\npublic class Wrap {}\n",
        "g/Globals.cs": "global using Acme.Wrap;\n",
        "a/Main.cs": "using static Acme.Util.Strings;\nnamespace App;\nclass Main { Wrap w; void M() { F(); } }\n",
        "a/Alias.cs": "using S = Acme.Util.Strings;\nnamespace App;\nclass Alias { S s; }\n",
    })
    assert g["a/Main.cs"] == ("l/Strings.cs", "l/Wrap.cs")
    assert g["a/Alias.cs"] == ("l/Strings.cs",)


def test_a_partial_type_links_every_file_in_the_nearest_project():
    g = _edges({
        "P/P.csproj": "<Project/>", "Q/Q.csproj": "<Project/>",
        "P/Big.cs": "namespace N { public partial class Big {} }\n",
        "P/Big.More.cs": "namespace N { public partial class Big {} }\n",
        "Q/Big.cs": "namespace N { public partial class Big {} }\n",
        "P/Use.cs": "namespace N { class Use { Big b; } }\n",
    })
    assert g["P/Use.cs"] == ("P/Big.More.cs", "P/Big.cs")


def test_twin_projects_that_tie_all_stay():
    g = _edges({
        "P/P.csproj": "<Project/>", "Q/Q.csproj": "<Project/>",
        "R/R.csproj": '<Project><ProjectReference Include="../P/P.csproj"/>'
                      '<ProjectReference Include="../Q/Q.csproj"/></Project>',
        "P/DupOne.cs": "namespace N { public class DupOne {} }\n",
        "Q/DupOne.cs": "namespace N { public class DupOne {} }\n",
        "R/Use.cs": "namespace N { class Use { DupOne d; } }\n",
    })
    assert g["R/Use.cs"] == ("P/DupOne.cs", "Q/DupOne.cs")


def test_files_with_no_namespace_share_the_global_namespace_across_projects():
    g = _edges({
        "m/src/Calc.cs": "public class Calc { public int Add(int a) => a; }\n",
        "m/tests/CalcTest.cs": "class CalcTest { void T() { new Calc().Add(1); } }\n",
    })
    assert g["m/tests/CalcTest.cs"] == ("m/src/Calc.cs",)


def test_csproj_project_references_limit_what_a_file_can_see():
    files = {
        "A/A.csproj": '<Project><ItemGroup><ProjectReference Include="..\\B\\B.csproj" /></ItemGroup></Project>',
        "B/B.csproj": '<Project><ItemGroup><ProjectReference Include="../D/D.csproj"/></ItemGroup></Project>',
        "C/C.csproj": "<Project/>", "D/D.csproj": "<Project/>",
        "A/Main.cs": "using Acme;\nnamespace App { class Main { Shared s; Deep d; } }\n",
        "B/Shared.cs": "namespace Acme { public class Shared {} }\n",
        "C/Shared.cs": "namespace Acme { public class Shared {} }\n",
        "D/Deep.cs": "namespace Acme { public class Deep {} }\n",
        "C/Alone.cs": "namespace Acme { class Alone { Shared s; } }\n",
    }
    g = _edges(files)
    assert g["A/Main.cs"] == ("B/Shared.cs", "D/Deep.cs")  # B directly, D through B
    assert g["C/Alone.cs"] == ("C/Shared.cs",)
    facts = repo_facts(frozenset(files), {p: t.encode() for p, t in files.items()})
    assert facts.cs_visible["A"] == frozenset({"A", "B", "D"})


def test_file_graph_includes_csharp_and_ignores_it_when_absent():
    files = {"s/p/A.cs": b"namespace P { public class A {} }\n",
             "s/q/B.cs": b"using P;\nnamespace Q { class B { A a; } }\n"}
    assert imports.file_graph(sorted(files), files)["s/q/B.cs"] == ("s/p/A.cs",)


def test_a_file_prefers_its_own_project_over_a_nearer_one():
    g = _edges({
        "A/A.csproj": '<Project><ProjectReference Include="x/z/Z.csproj"/></Project>',
        "A/x/z/Z.csproj": "<Project/>",
        "A/Dup.cs": "namespace N { public class Dup {} }\n",
        "A/x/z/Dup.cs": "namespace N { public class Dup {} }\n",
        "A/x/y/Use.cs": "namespace N { class Use { Dup d; } }\n",
    })
    assert g["A/x/y/Use.cs"] == ("A/Dup.cs",)
