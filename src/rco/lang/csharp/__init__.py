"""C#: the code contract, import edges and test rules.

Edges: `using N;` (`using static N.T;`, `using A = N.T;`, `global using N;`)
and the file's own namespace with its parents map to the files that declare a
type the importer names in that namespace, so no `using` is needed inside the
namespace. A project's .csproj ProjectReference edges (followed transitively)
limit which projects a file can see; a file outside every project sees all.
"""
from __future__ import annotations

from rco.lang.csharp.edges import _cs, index
from rco.lang.csharp.extract import CSharpExtractor
from rco.lang.spec import Language


def is_test(parts: list[str]) -> bool:  # xUnit, NUnit, MSTest: *Tests.cs, or a *.Tests project directory
    name, dirs = parts[-1], set(parts[:-1])
    return (name.removesuffix(".cs").endswith(("Test", "Tests", "TestCase", "Fixture"))
            or any(d.lower() in ("test", "tests") or d.endswith((".Tests", ".Test", ".UnitTests"))
                   for d in dirs))


LANGUAGE = Language(
    name="csharp", exts=(".cs",), extractor=CSharpExtractor(), index=index, edges=_cs,
    manifest_suffixes=(".csproj",), is_test=is_test,
    build_files=("*.csproj", "*.sln", "*.slnx", "*.props", "*.targets", "global.json",
                 "nuget.config", "NuGet.Config"),
    decls=(r"^[ \t]*(?:(?!return\b|new\b|else\b|throw\b|case\b|yield\b|await\b)[^\s(){};=]+[ \t]+)+"
           r"{n}\s*[(<]",),
    fn_words={"csharp": ""},
)
