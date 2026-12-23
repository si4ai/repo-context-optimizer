"""External imports of one Go file (rco.lang.go.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_go_externals_keep_the_standard_library_and_a_repo_path_for_each_module():
    files = {"go.mod": "module example.com/app\n",
             "main.go": ('package main\nimport (\n\t"fmt"\n\t"net/http"\n\t"github.com/gin-gonic/gin/binding"\n'
                         '\t"gopkg.in/yaml.v3"\n\t"example.com/app/util"\n\t"C"\n\t// "dead.example/x"\n)\n'),
             "util/u.go": "package util\n"}
    assert _ext(files, "main.go") == ("fmt", "github.com/gin-gonic/gin", "gopkg.in/yaml.v3", "net/http")
