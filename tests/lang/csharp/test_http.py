"""C# route extractor: ASP.NET controllers and minimal APIs."""
from rco.core.model import SourceFile
from rco.lang.csharp.http import CSharpHttpExtractor


def read(text, path="x.cs"):
    return CSharpHttpExtractor().extract(SourceFile(path, "b", text.encode()))


def shape(nodes):
    return [(n.name, n.doc, [(c.name, dict(c.attrs), c.doc) for c in n.children]) for n in nodes]


def names(nodes):
    return [n.name for n in nodes]


CONTROLLER = '''[ApiController]
[Route("api/[controller]")]
public class UsersController : ControllerBase {
    [HttpGet]
    public IActionResult List() => Ok();
    [HttpGet("{id}")]
    public IActionResult Get(int id) => Ok();
    [HttpPost, Route("make")]
    public IActionResult Make() => Ok();
    [HttpDelete("/abs/{id}")]
    public IActionResult Del(int id) => Ok();
}
'''

MINIMAL = '''var app = builder.Build();
app.MapGet("/health", () => "ok");
var api = app.MapGroup("/api");
api.MapPost("users", (User u) => u);
app.MapGroup("/v2").MapDelete("/users/{id}", (int id) => id);
'''


def test_a_controller_joins_its_route_prefix_and_controller_token():
    assert names(read(CONTROLLER)) == ["GET /api/users", "GET /api/users/{id}", "POST /api/users/make",
                                       "DELETE /abs/{id}"]


def test_minimal_apis_take_the_prefix_of_their_group():
    assert names(read(MINIMAL)) == ["GET /health", "POST /api/users", "DELETE /v2/users/{id}"]


def test_a_file_with_no_route_gives_nothing():
    assert read("class A { void Map() {} }") == []
    assert read('class A { string s = "[HttpGet]"; }') == []
