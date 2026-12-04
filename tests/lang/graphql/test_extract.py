"""GraphQL contract index (rco.lang.graphql.extract): top-level definitions by name, no fields."""
from rco.core.model import Kind, SourceFile
from rco.lang.graphql.extract import GraphqlExtractor, definitions

SDL = '''# The schema.
schema { query: Query }
"""A user."""
type User @key(fields: "id") { id: ID! }
extend type Query { me: User }
input NewUser { name: String! }
enum Role { ADMIN USER }
union Item = User
scalar Date
interface Node { id: ID! }
directive @key(fields: String!) on OBJECT
# type Gone { x: Int }
query Me { me { id ... on User { id } } }
mutation Add($n: NewUser!) { add(n: $n) { id } }
fragment UserBits on User { id }
{ me { id } }
'''


def test_definitions_by_name_and_kind():
    got = [(n.kind, n.name, dict(n.attrs)["kind"]) for n in definitions(SDL)]
    assert got == [(Kind.CLASS, "schema", "schema"), (Kind.CLASS, "User", "type"),
                   (Kind.CLASS, "extend Query", "type"), (Kind.CLASS, "NewUser", "input"),
                   (Kind.CLASS, "Role", "enum"), (Kind.CLASS, "Item", "union"), (Kind.CLASS, "Date", "scalar"),
                   (Kind.CLASS, "Node", "interface"), (Kind.CLASS, "key", "directive"),
                   (Kind.FUNCTION, "Me", "query"), (Kind.FUNCTION, "Add", "mutation"),
                   (Kind.FUNCTION, "UserBits", "fragment")]


def test_extractor_wraps_the_file():
    ex = GraphqlExtractor()
    assert ex.claims("a/s.graphql") and ex.claims("a/q.gql") and ex.claims("a/s.graphqls")
    [mod] = ex.extract(SourceFile("a/s.graphql", "0", SDL.encode()))
    assert mod.kind is Kind.SRCMODULE and dict(mod.attrs) == {"lang": "graphql"} and mod.doc == "The schema."
