"""Rust code contract (rco.lang.rust.extract)."""
from pathlib import Path

from rco.lang.rust.extract import RustExtractor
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


def test_rust_pub_items_impls_and_lifetimes():
    flat = _flat(_nodes(RustExtractor(), "core/lib.rs", _fix("core/lib.rs")))
    assert flat["core/lib.rs"].doc == "Core types for the job engine."
    job = flat["Job"]
    assert job.sig == "<'a>"
    assert dict(job.attrs) == {"derive": "Clone, Debug", "kind": "struct"}
    assert job.doc == "One job."
    assert {"Job.id", "Job.name", "Job.new"} <= set(flat)
    assert "Job.secret" not in flat and "Job.hidden" not in flat
    assert flat["Job.new"].sig == "(id: JobId, name: &'a str) -> Self"
    assert flat["State.Running"].sig == "{ pid: u32 }"
    assert dict(flat["State"].attrs)["trait"] == "fmt::Display"
    assert flat["State.fmt"].kind is Kind.METHOD
    assert flat["Runner.run"].kind is Kind.METHOD
    assert flat["spawn"].sig == "<T: Runner>(r: T) -> Option<T::Output> where T: Send"
    assert "private_fn" not in flat
    assert flat["JobId"].sig == "= u64"
    assert dict(flat["MAX_JOBS"].attrs)["value"] == "64"
    assert flat["pub use"].sig == '["crate::queue::{Queue, Item}"]'


def test_a_tuple_struct_shows_its_pub_fields_by_position():
    src = ("pub struct Meters(pub f64, f64, pub Vec<u8>);\npub struct Unit;\n"
           "pub struct Pt<T>(pub(crate) T) where T: Copy;\nstruct Hidden(pub u8);\n")
    nodes = {n.name: n for n in _nodes(RustExtractor(), "a.rs", src)[0].children}
    assert [(f.name, f.sig) for f in nodes["Meters"].children] == [("0", "f64"), ("2", "Vec<u8>")]
    assert [(f.name, f.sig, dict(f.attrs)) for f in nodes["Pt"].children] == [("0", "T", {"vis": "pub(crate)"})]
    assert nodes["Unit"].children == () and "Hidden" not in nodes
