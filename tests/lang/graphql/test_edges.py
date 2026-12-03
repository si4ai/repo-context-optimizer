"""GraphQL edges (rco.lang.graphql.edges): `#import` and the graphql-codegen outputs."""
from rco.core.edges import file_edges, repo_facts
from rco.lang.graphql.edges import generated


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_hash_import_resolves_from_the_files_directory():
    files = {"q/me.graphql": '#import "./frag.graphql"\n#import "../missing.graphql"\nquery Me { me { ...F } }\n',
             "q/frag.graphql": "fragment F on User { id }\n"}
    assert _edges(files, "q/me.graphql") == ("q/frag.graphql",)


PATHS = frozenset(["web/schema.graphql", "web/src/q/a.graphql", "web/src/q/b.gql", "web/src/gql/graphql.ts",
                   "web/src/gql/index.ts", "web/src/app.ts", "web/other.graphql"])


def test_yaml_directory_output_and_globs():
    got = generated("web/codegen.yml", "schema: ./schema.graphql\ndocuments:\n  - 'src/**/*.{graphql,gql}'\n"
                    "generates:\n  src/gql/:\n    preset: client\n", PATHS)
    ins = ("web/schema.graphql", "web/src/q/a.graphql", "web/src/q/b.gql")
    assert got == {"web/src/gql/graphql.ts": ins, "web/src/gql/index.ts": ins}


def test_ts_config_file_output_negated_glob_and_url_schema():
    got = generated("web/codegen.ts", 'export default { schema: ["http://api/graphql", "./schema.graphql"], '
                    'documents: ["src/**/*.graphql", "!src/q/a.graphql"], '
                    'generates: { "./src/gql/graphql.ts": { plugins: [] } } }', PATHS)
    assert got == {"web/src/gql/graphql.ts": ("web/schema.graphql",)}


def test_no_graphql_input_no_output():
    assert generated("web/codegen.yml", "schema: http://api/graphql\ngenerates:\n  src/gql/graphql.ts: {}\n",
                     PATHS) == {}
