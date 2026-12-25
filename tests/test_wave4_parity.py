"""regression tests for wave 4 parity features across languages."""
from rco.core.edges import file_edges, file_externals, repo_facts
from rco.core.model import SourceFile
from rco.lang import os_signals
from rco.lang.engine import scan as lang_scan
from rco.lang.java.http import JavaHttpExtractor, KotlinHttpExtractor
from rco.lang.ruby.cli import RubyCliExtractor
from rco.lang.sh.edges import TEST_PATTERNS
from rco.lang.sh.testfns import spans as sh_spans, unsure as sh_unsure


def test_tsconfig_extends_workspace_package_and_include_exclude():
    files = {
        "packages/config/package.json": '{"name": "@acme/tsconfig", "main": "base.json"}\n',
        "packages/config/base.json": '{"compilerOptions": {"paths": {"@lib/*": ["../../src/lib/*"]}}}\n',
        "tsconfig.json": '{"extends": "@acme/tsconfig", "include": ["src/**/*"], "exclude": ["src/ignored/**"]}\n',
        "src/lib/util.ts": "export const u = 1;\n",
        "src/app.ts": 'import { u } from "@lib/util";\n',
        "src/ignored/skip.ts": 'import { u } from "@lib/util";\n',
    }
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    assert file_edges("src/app.ts", srcs["src/app.ts"], facts) == ("src/lib/util.ts",)
    assert file_edges("src/ignored/skip.ts", srcs["src/ignored/skip.ts"], facts) == ()


def test_go_work_module_to_module_replace():
    files = {
        "go.work": "go 1.22\nuse (\n  ./app\n  ./fork\n)\nreplace example.com/orig => example.com/fork v0.0.0\n",
        "app/go.mod": "module example.com/app\n",
        "fork/go.mod": "module example.com/fork\n",
        "fork/pkg/h.go": "package pkg\nfunc Help() {}\n",
        "app/main.go": 'package main\nimport "example.com/orig/pkg"\nfunc main() { pkg.Help() }\n',
    }
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    assert file_edges("app/main.go", srcs["app/main.go"], facts) == ("fork/pkg/h.go",)


def test_swift_nsclassfromstring_edge():
    files = {
        "Package.swift": 'let package = Package(name: "App", targets: [.target(name: "App")])\n',
        "Sources/App/Worker.swift": "public class Worker {}\n",
        "Sources/App/Loader.swift": 'let cls: AnyClass? = NSClassFromString("App.Worker")\n',
    }
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    assert file_edges("Sources/App/Loader.swift", srcs["Sources/App/Loader.swift"], facts) == ("Sources/App/Worker.swift",)


def test_per_method_os_markers_and_junit_assume():
    py_all_linux = (
        "import sys, pytest\n"
        "@pytest.mark.skipif(sys.platform != 'linux', reason='linux')\ndef test_one(): pass\n"
        "@pytest.mark.skipif(sys.platform != 'linux', reason='linux')\ndef test_two(): pass\n"
    )
    _sens, only = os_signals.scan("python", py_all_linux)
    assert only and only[0][0] == frozenset({"linux"})

    py_mixed = (
        "import sys, pytest\n"
        "@pytest.mark.skipif(sys.platform != 'linux', reason='linux')\ndef test_one(): pass\n"
        "def test_common(): pass\n"
    )
    _, only_m = os_signals.scan("python", py_mixed)
    assert only_m == []

    java_all_win = (
        "class T {\n"
        "  @EnabledOnOs(OS.WINDOWS)\n  @Test\n  void a() {}\n"
        "  @EnabledOnOs(OS.MAC)\n  @Test\n  void b() {}\n"
        "}\n"
    )
    _, only_j = os_signals.scan("java", java_all_win)
    assert only_j and only_j[0][0] == frozenset({"windows", "macos"})

    java_assume = 'class T { @Test void a() { assumeTrue(System.getProperty("os.name").contains("Linux")); } }\n'
    sens_a, _only_a = os_signals.scan("java", java_assume)
    assert bool(sens_a) is True


def test_pester_test_patterns_spans_and_bats_load():
    assert "name:*.Tests.ps1" in TEST_PATTERNS
    ps = '''
beforeAll { . "$PSScriptRoot/util.ps1" }
describe "math" {
    It "adds numbers" {
        1 + 1 | should -be 2
    }
}
'''
    sc = lang_scan(ps, "sh")
    assert not sh_unsure(sc)
    sp = sh_spans(sc)
    assert any(s.kind == "test" and s.name == "adds numbers" for s in sp)
    assert any(s.kind == "hook" for s in sp)

    files = {
        "test/test_helper/common.bash": "helper() { echo ok; }\n",
        "test/app.bats": "load 'test_helper/common'\n@test 'runs' { helper; }\n",
    }
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    assert file_edges("test/app.bats", srcs["test/app.bats"], facts) == ("test/test_helper/common.bash",)


def test_jaxrs_ktor_and_ruby_optionparser_rake():
    jaxrs = '@Path("/api/users")\npublic class Users {\n  @GET @Path("/{id}") public String one() { return ""; }\n}\n'
    j_nodes = JavaHttpExtractor().extract(SourceFile("Users.java", "b", jaxrs.encode()))
    assert any(n.kind == "route" and n.name == "GET /api/users/{id}" for n in j_nodes)

    ktor = 'fun Application.routes() { routing { route("/v1") { get("/items") { } } } }\n'
    k_nodes = KotlinHttpExtractor().extract(SourceFile("Routes.kt", "b", ktor.encode()))
    assert any(n.kind == "route" and n.name == "GET /v1/items" for n in k_nodes)

    rb = '''
OptionParser.new do |opts|
  opts.on("-v", "--verbose", "verbose output") {}
end
namespace :db do
  desc "migrate database"
  task :migrate do
  end
end
'''
    r_nodes = RubyCliExtractor().extract(SourceFile("Rakefile", "b", rb.encode()))
    all_r = r_nodes + [c for n in r_nodes for c in n.children]
    names = {(n.kind, n.name) for n in all_r}
    assert ("flag", "--verbose") in names
    assert ("command", "db:migrate") in names


def test_externals_parity_across_declarative_and_stub_languages():
    files = {
        "types.pyi": "import requests\n",
        "api.proto": 'import "google/protobuf/timestamp.proto";\n',
        "style.css": '@import url("https://cdn.example.com/a.css");\n',
        "schema.graphql": '#import "@acme/schema.graphql"\n',
        "main.tf": 'module "vpc" { source = "terraform-aws-modules/vpc/aws" }\n',
        "Dockerfile": "FROM python:3.13-slim\n",
        "run.ps1": "Import-Module pester\n",
    }
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    assert "requests" in file_externals("types.pyi", srcs["types.pyi"], facts)
    assert "google/protobuf/timestamp.proto" in file_externals("api.proto", srcs["api.proto"], facts)
    assert "https://cdn.example.com/a.css" in file_externals("style.css", srcs["style.css"], facts)
    assert "@acme/schema.graphql" in file_externals("schema.graphql", srcs["schema.graphql"], facts)
    assert "terraform-aws-modules/vpc/aws" in file_externals("main.tf", srcs["main.tf"], facts)
    assert "python:3.13-slim" in file_externals("Dockerfile", srcs["Dockerfile"], facts)
    assert "pester" in file_externals("run.ps1", srcs["run.ps1"], facts)
