"""External imports of one CSharp file (rco.lang.csharp.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_csharp_externals_are_the_namespace_heads_the_repo_does_not_declare():
    files = {"Util.cs": "namespace Acme.Core;\npublic class Util {}\n",
             "App.cs": ("using System;\nusing System.Net.Http;\nusing Acme.Core;\nusing Newtonsoft.Json;\n"
                        "using Microsoft.EntityFrameworkCore.Query;\nnamespace Acme;\nclass App {}\n")}
    assert _ext(files, "App.cs") == ("Microsoft.EntityFrameworkCore.Query", "Newtonsoft.Json", "System", "System.Net.Http")
