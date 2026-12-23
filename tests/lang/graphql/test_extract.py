"""GraphQL contract index (rco.lang.graphql.extract): top-level definitions by name, with fields and enum values."""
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


def test_types_show_their_fields_and_enums_show_their_values():
    by = {n.name: n for n in definitions(SDL) if n.kind is Kind.CLASS}
    assert [(f.name, f.sig) for f in by["User"].children] == [("id", "ID!")]
    assert [(f.name, f.sig) for f in by["NewUser"].children] == [("name", "String!")]
    assert [(f.name, f.sig) for f in by["Node"].children] == [("id", "ID!")]
    assert [f.name for f in by["Role"].children] == ["ADMIN", "USER"]
    assert by["Item"].children == () and by["Date"].children == ()
    src = "input Filter { name: String, age: Int }\ntype Q { search(q: String!, n: Int = 1): [User!]! }\n"
    got = {n.name: [(f.name, f.sig) for f in n.children] for n in definitions(src)}
    assert got["Filter"] == [("name", "String"), ("age", "Int")]
    assert got["Q"] == [("search", "(q: String!, n: Int = 1) [User!]!")]


DESCRIBED = '''#import "./types.graphql"
"""
The root query.
More text.
"""
type Query {
  "The current user."
  me: User
  """
  Find one.
  """
  find(id: ID!): User
  plain: Int
}
"An enum."
enum Role {
  "Everything."
  ADMIN
  USER
}
'''


def test_descriptions_are_the_doc_and_an_import_directive_is_not_the_file_doc():
    (mod,) = GraphqlExtractor().extract(SourceFile("schema.graphql", "0", DESCRIBED.encode()))
    assert mod.doc == ""
    query, role = mod.children
    assert query.doc == "The root query."
    assert [(f.name, f.doc) for f in query.children] == [("me", "The current user."), ("find", "Find one."), ("plain", "")]
    assert role.doc == "An enum." and [(v.name, v.doc) for v in role.children] == [("ADMIN", "Everything."), ("USER", "")]


def test_a_comment_after_the_import_directive_is_still_the_file_doc():
    (mod,) = GraphqlExtractor().extract(SourceFile("s.graphql", "0", b'#import "./t.graphql"\n# Shapes.\ntype A { x: Int }\n'))
    assert mod.doc == "Shapes."
