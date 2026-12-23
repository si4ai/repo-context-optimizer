"""Go route extractor: net/http, gin, echo, chi and gorilla."""
from rco.core.model import SourceFile
from rco.lang.go.http import GoHttpExtractor


def read(text, path="x.go"):
    return GoHttpExtractor().extract(SourceFile(path, "b", text.encode()))


def shape(nodes):
    return [(n.name, n.doc, [(c.name, dict(c.attrs), c.doc) for c in n.children]) for n in nodes]


def names(nodes):
    return [n.name for n in nodes]


SRC = '''package main
func main() {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /users/{id}", h)
	http.HandleFunc("/health", h)
	r.HandleFunc("/old", h).Methods("GET", "POST")
	g := gin.Default()
	api := g.Group("/api")
	api.GET("/ping", h)
	g.POST("/x", h)
	r.Route("/v2", func(r chi.Router) {
		r.Get("/items", h)
	})
	resp, _ := client.Get("http://example.com")
	cache.Get("key")
}
'''


def test_routes_of_each_router_with_groups_and_methods():
    assert sorted(names(read(SRC))) == sorted([
        "GET /api/ping", "POST /x", "GET /v2/items", "GET /users/{id}", "ANY /health", "GET /old",
        "POST /old"])


def test_a_test_file_is_not_read():
    assert GoHttpExtractor().claims("a_test.go") is False
