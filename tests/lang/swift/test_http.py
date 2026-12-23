"""Swift route extractor: Vapor."""
from rco.core.model import SourceFile
from rco.lang.swift.http import SwiftHttpExtractor


def read(text, path="x.swift"):
    return SwiftHttpExtractor().extract(SourceFile(path, "b", text.encode()))


def shape(nodes):
    return [(n.name, n.doc, [(c.name, dict(c.attrs), c.doc) for c in n.children]) for n in nodes]


def names(nodes):
    return [n.name for n in nodes]


SRC = '''import Vapor
func routes(_ app: Application) throws {
    app.get { req in "x" }
    app.get("health") { req in "ok" }
    app.post("users", ":id", "x") { req in "y" }
    let todos = app.grouped("todos")
    todos.get(use: index)
    todos.delete(":todoID", use: delete)
    app.group("v2") { v2 in
        v2.get("ping") { req in "p" }
    }
    dict.get("key")
}
'''


def test_vapor_routes_join_groups_and_path_parts():
    assert names(read(SRC)) == ["GET /", "GET /health", "POST /users/:id/x", "GET /todos",
                                "DELETE /todos/:todoID", "GET /v2/ping"]


def test_a_file_that_does_not_import_vapor_gives_nothing():
    assert read('app.get("health") { }') == []
