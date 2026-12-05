"""JS/TS Express-style HTTP routes (rco.lang.js.http)."""
from rco.core.model import Kind, SourceFile
from rco.lang.js.http import JsHttpExtractor

EX = JsHttpExtractor()

SRC = '''\
import express from "express";
const app = express();
app.get("/users", handler);
app.post("/users", handler);
app.delete("/users/:id", handler);
app.all("/health", handler);
router.patch("/x", handler);
'''


def test_express_verbs_are_routes():
    nodes = EX.extract(SourceFile("web.ts", "0", SRC.encode()))
    assert [(n.kind, n.name) for n in nodes] == [
        (Kind.ROUTE, "GET /users"), (Kind.ROUTE, "POST /users"),
        (Kind.ROUTE, "DELETE /users/:id"), (Kind.ROUTE, "ANY /health"),
        (Kind.ROUTE, "PATCH /x"),
    ]


def test_a_non_path_get_is_not_a_route():
    src = 'obj.get("name"); map.get(key);\napp.get(path, handler);\n'
    assert EX.extract(SourceFile("a.js", "0", src.encode())) == []


def test_a_test_file_is_skipped():
    assert EX.extract(SourceFile("web.test.ts", "0", SRC.encode())) == []
    assert not EX.claims("src/web.spec.ts") and EX.claims("src/web.ts")
