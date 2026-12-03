"""tools/concept_a4.py: function-level arm A4 (card 1443) on the card 1377 harness."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import concept_a4 as a4  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "baseline" / "concepts"

PY = '''
"""module doc"""


def load_config(path, *, strict=False):
    """Read the config file."""
    return parse(open(path).read())


class Session(Base):
    """An HTTP session."""
    timeout = make_timeout()

    def send(self, request):
        return self.adapter.send(request)
'''

GO = '''package gin

// Engine is the framework's instance.
type Engine struct {
}

// ServeHTTP conforms to the http.Handler interface.
func (engine *Engine) ServeHTTP(w http.ResponseWriter, req *http.Request) {
	engine.handleHTTPRequest(c)
}

func New(opts ...OptionFunc) *Engine {
	return debugPrintWARNINGNew()
}
'''

JS = '''
/**
 * Create an instance of Axios
 */
function createInstance(defaultConfig) {
  const context = new Axios(defaultConfig);
  return bind(Axios.prototype.request, context);
}

export class CanceledError extends AxiosError {}

const isURLSameOrigin = (url) => resolveURL(url);
'''


def test_python_nodes_carry_name_args_doc_and_calls():
    nodes = {n["qual"]: n for n in a4.py_nodes(PY)}
    assert set(nodes) == {"load_config", "Session", "Session.send"}
    lc = nodes["load_config"]
    assert lc["kind"] == "function"
    assert lc["args"] == ["path", "strict"]
    assert lc["doc"] == "Read the config file."
    assert lc["calls"] == ["open", "parse", "read"]
    s = nodes["Session"]
    assert s["kind"] == "class" and s["extra"] == ["Base"]
    # class calls exclude its methods' bodies
    assert s["calls"] == ["make_timeout"]
    assert nodes["Session.send"]["args"] == ["request"]


def test_go_and_js_nodes_by_regex():
    go = {n["qual"]: n for n in a4.regex_nodes(GO, "go")}
    assert go["Engine"]["kind"] == "class"
    assert go["ServeHTTP"]["kind"] == "method"
    assert go["ServeHTTP"]["doc"].startswith("ServeHTTP conforms")
    assert "handleHTTPRequest" in go["ServeHTTP"]["calls"]
    js = {n["qual"]: n for n in a4.regex_nodes(JS, "js")}
    assert set(js) == {"createInstance", "CanceledError", "isURLSameOrigin"}
    assert js["createInstance"]["doc"] == "Create an instance of Axios"
    assert "bind" in js["createInstance"]["calls"]
    assert js["isURLSameOrigin"]["args"] == ["url"]


def test_node_tokens_have_no_path():
    n = {"name": "load_config", "kind": "function", "args": ["path"], "doc": "", "calls": [], "extra": []}
    toks = a4.node_tokens(n)
    assert "load_config" in toks and "load" in toks and "config" in toks
    assert toks[0] == "function"


def _repo():
    return {"files": {
        "a.py": [{"qual": "f", "name": "f", "kind": "function", "tokens": [], "calls": ["g", "get"]}],
        "b.py": [{"qual": "g", "name": "g", "kind": "function", "tokens": [], "calls": []}],
        "c.py": [{"qual": f"get{i}", "name": "get", "kind": "function", "tokens": [], "calls": []} for i in range(4)],
    }}


def test_graph_resolves_by_name_and_skips_ambiguous_names():
    ids, nb = a4.build_graph(_repo())
    f = ids.index(("a.py", "f"))
    g = ids.index(("b.py", "g"))
    # f calls g: one hop both ways; `get` has 4 definitions (> MAX_RESOLVE) and is skipped
    assert nb[f] == [g]
    assert nb[g] == [f]


def test_spread_is_one_hop_with_fixed_alpha():
    rn = a4.RepoNodes("r", _repo())
    own = [dict() for _ in rn.ids]
    f = rn.index[("a.py", "f")]
    g = rn.index[("b.py", "g")]
    own[g] = {"sec.auth": 1.0}
    spr = rn.spread(own)
    assert spr[f]["sec.auth"] == a4.ALPHA * 1.0
    assert spr[g]["sec.auth"] == (1 - a4.ALPHA) * 1.0
    # a node with no neighbours keeps its own scores
    lone = rn.index[("c.py", "get0")]
    assert spr[lone] == {}


def test_rollup_is_mean_of_top_k():
    scores = [{"x": 0.9}, {"x": 0.1}, {"x": 0.5}, {"x": 0.7}, {}]
    r = a4.rollup(scores, [0, 1, 2, 3, 4])
    assert abs(r["x"] - (0.9 + 0.7 + 0.5) / 3) < 1e-12
    assert a4.rollup(scores, []) == {}


def test_three_way_choice_ties_go_to_the_simpler_side():
    gold = {("r", "file", "a"): {"c1"}, ("r", "file", "b"): set()}
    same = {("r", "file", "a"): {"c1": 1.0}, ("r", "file", "b"): {"c1": 0.0}}
    worse = {("r", "file", "a"): {"c1": 0.0}, ("r", "file", "b"): {"c1": 1.0}}
    # all three equal: names
    ch = a4.three_way_choice(gold, {"names": (same, 0.5), "model": (same, 0.5), "nodes": (same, 0.5)}, ["c1"])
    assert ch == {"c1": "names"}
    # only nodes is right: nodes
    ch = a4.three_way_choice(gold, {"names": (worse, 0.5), "model": (worse, 0.5), "nodes": (same, 0.5)}, ["c1"])
    assert ch == {"c1": "nodes"}


def test_committed_a4_run_is_not_kept_and_a3_reproduces():
    run = json.loads((DATA / "model-tfidf-lr-a4-run.json").read_text(encoding="utf-8"))
    assert run["a3_recomputed_val"] == run["a3_committed_val"]
    assert [a["arm"] for a in run["arms"]] == ["A4", "A4p"]
    assert not any(a["kept"] for a in run["arms"])
    assert run["best_arm"] == "A3"
    assert "final" not in run
