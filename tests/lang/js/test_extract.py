"""JS/TS code contract (rco.lang.js.extract)."""
from pathlib import Path

from rco.core import build, fixture
from rco.lang.js.extract import JsExtractor
from rco.core.model import Kind, SourceFile, Tree, walk

HERE = Path(__file__).resolve().parents[2]

FIX = HERE / "fixtures" / "polyglot_basic"


def _nodes(ex, path, text):
    return ex.extract(SourceFile(path, "0", text.encode()))


def _flat(nodes):
    t = Tree("m", "", (), tuple(nodes))
    return {key.split(":", 2)[2]: n for key, n in walk(t)}


def _fix(rel):
    return (FIX / rel).read_text()


def test_ts_module_exports_only():
    flat = _flat(_nodes(JsExtractor(), "web/api.ts", _fix("web/api.ts")))
    top = flat["web/api.ts"]
    assert top.kind is Kind.SRCMODULE
    assert dict(top.attrs) == {"lang": "ts", "module": "esm"}
    assert top.doc == "Typed client for the jobs API."
    assert flat["getJob"].sig == "(id: JobId, opts: { cache?: boolean } = {}): Promise<Job>"
    assert dict(flat["getJob"].attrs) == {"async": "1"}
    assert flat["getJob"].doc == "Fetch one job by id."
    assert flat["listJobs"].sig == "(limit = 10): Promise<Job[]>"
    assert "helper" not in flat  # not exported
    assert flat["Job"].doc == "One job row as the API returns it."
    assert flat["Job.state"].sig == '"queued" | "done"'
    assert flat["Job.retry"].kind is Kind.METHOD
    assert flat["JobId"].sig == "= string | number"
    assert {"Color.Red", "Color.Green"} <= set(flat)
    assert dict(flat["MAX_JOBS"].attrs)["value"] == "50"
    cls = flat["JobClient"]
    assert cls.sig == "extends Base implements Client"
    assert {"JobClient.constructor", "JobClient.cancel", "JobClient.count",
            "JobClient.VERSION"} <= set(flat)
    assert not {"JobClient.token", "JobClient.#secret", "JobClient._internal"} & set(flat)
    assert flat["JobClient.cancel"].doc == "Cancel a job."
    assert flat["exports"].sig == '["default", "half"]'


def test_js_script_iife_and_global_exports():
    flat = _flat(_nodes(JsExtractor(), "web/http.js", _fix("web/http.js")))
    assert dict(flat["web/http.js"].attrs)["module"] == "script"
    assert flat["request"].sig == "(url, opts)"
    assert "_private" not in flat
    assert flat["exports"].sig == '["WebHttp"]'


def test_js_braces_in_strings_regex_and_comments_do_not_shift_depth():
    src = ('const A = "{";\nconst B = /[{]/;\n// {\n/* { */\nconst C = `${"{"}`;\n'
           'function after(x) { return x; }\n')
    flat = _flat(_nodes(JsExtractor(), "a.js", src))
    assert "after" in flat


def test_js_signature_change_is_a_contract_change_and_body_change_is_not(tmp_path):
    from rco.core import diff
    base = {"web/a.js": "export function f(a) { return a; }\n"}
    repo, a = fixture.make_repo(tmp_path / "d", base)
    _, b = fixture.make_repo(tmp_path / "d", {"web/a.js": "export function f(a) { return a + 1; }\n"})
    _, c = fixture.make_repo(tmp_path / "d", {"web/a.js": "export function f(a, b) { return a; }\n"})
    assert diff.diff_maps(build.build_map(repo, a), build.build_map(repo, b)).exit_code() == 0
    rep = diff.diff_maps(build.build_map(repo, b), build.build_map(repo, c))
    assert rep.exit_code() == 1
    assert any("f" in str(ch) for ch in rep.to_obj()["changes"])


def test_js_nested_template_literals_keep_later_functions():
    src = ("function first(rows) {\n"
           "  return `<tr>${rows.map(r => `<td>${r}</td>`).join(\"\")}</tr>`;\n"
           "}\n"
           "function second() { return `a ${ {x: 1}.x } b`; }\n"
           "function third() {}\n")
    flat = _flat(_nodes(JsExtractor(), "a.js", src))
    assert {"first", "second", "third"} <= set(flat)


def test_js_nodes_default_module_to_the_path_name():
    flat = _flat(_nodes(JsExtractor(), "web/api.ts", _fix("web/api.ts")))
    assert flat["web/api.ts"].module == "web.api"
    assert flat["getJob"].module == "web.api"


def test_js_module_header_overrides_the_path_name():
    src = "// module: custom.js\nexport function f(a) { return a; }\n"
    [top] = _nodes(JsExtractor(), "web/a.js", src)
    assert top.module == "custom.js"
    assert top.children[0].module == "custom.js"
