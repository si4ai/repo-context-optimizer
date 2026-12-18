"""Card 1594 step 4: OutlineReader and ContractReader give the nodes and contracts the
build and pack paths computed from bytes, read the blob only on a miss, and keep the rows
the facts store already held."""
from __future__ import annotations

from rco.core import build, fixture, gitread
from rco.core.contract import changed_names, public_contract
from rco.core.model import SourceFile
from rco.core.outline import ContractReader, OutlineReader
from rco.core.pack import _changed
from rco.core.reader import BaseReader, GitSource
from rco.core.sources import Sources

FILES = {
    "pkg/core.py": "def add(a, b):\n    return a + b\n\n\nclass Box:\n    def get(self):\n        return 1\n",
    "pkg/use.py": "from pkg.core import add\n\n\ndef twice(x):\n    return add(x, x)\n",
    "web/index.js": "function run() { return 1; }\nmodule.exports = { run };\n",
    "README.md": "# pkg\n",
}


def _repo(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    root, sha = fixture.make_repo(tmp_path / "r", FILES)
    ents = gitread.ls_tree(root, sha)
    return root, ents


def test_outline_reader_nodes_equal_the_computed_nodes_and_a_hit_reads_nothing(tmp_path, monkeypatch):
    root, ents = _repo(tmp_path, monkeypatch)
    raw = gitread.read_blobs(root, [e.blob for e in ents])
    data = {e.path: raw[e.blob] for e in ents}
    reader = BaseReader(GitSource(root))
    outline = reader.like(OutlineReader)
    gitread.BLOB_READS.clear()
    for e in ents:
        want = build._compute_file_nodes(SourceFile(e.path, e.blob, data[e.path]), False)
        assert outline.nodes(root, e.path, e.blob) == want, e.path
    assert sorted(gitread.BLOB_READS) == sorted(e.blob for e in ents)
    gitread.BLOB_READS.clear()
    again = BaseReader(GitSource(root)).like(OutlineReader)  # a new run, same facts store
    for e in ents:
        assert again.nodes(root, e.path, e.blob) == build._compute_file_nodes(
            SourceFile(e.path, e.blob, data[e.path]), False)
    assert gitread.BLOB_READS == []
    assert build.nodes_of_blob(root, ents[0].path, ents[0].blob) == again.nodes(root, ents[0].path, ents[0].blob)
    assert gitread.BLOB_READS == []


def test_outline_reader_answers_from_the_file_node_rows_fill_file_nodes_wrote(tmp_path, monkeypatch):
    from rco.core import memo
    from rco.store.facts import scope
    root, ents = _repo(tmp_path, monkeypatch)
    with scope():
        with memo.scope():
            build.fill_file_nodes(build.read_sources(root, ents, frozenset()), frozenset())
        gitread.BLOB_READS.clear()
        outline = BaseReader(GitSource(root)).like(OutlineReader)
        with memo.scope():  # a new run: nothing in the memo, the rows are on disk
            for e in ents:
                outline.nodes(root, e.path, e.blob)
        assert gitread.BLOB_READS == []


def test_contract_reader_contracts_equal_public_contract_and_changed_names(tmp_path, monkeypatch):
    root, ents = _repo(tmp_path, monkeypatch)
    raw = gitread.read_blobs(root, [e.blob for e in ents])
    data = {e.path: raw[e.blob] for e in ents}
    src = Sources(root, ents)
    paths = [e.path for e in ents]
    got = src.reader.like(ContractReader).contracts(src, paths)
    for e in ents:
        assert got[e.path] == public_contract(e.path, data[e.path]), e.path
    head = {p: FILES[p].replace("def add(a, b)", "def add(a, b, c=0)").encode() for p in paths}
    for p in paths:
        assert _changed(got[p], public_contract(p, head[p])) == changed_names(p, data[p], head[p])
    assert _changed(got["pkg/core.py"], public_contract("pkg/core.py", head["pkg/core.py"]))
    gitread.BLOB_READS.clear()
    src2 = Sources(root, ents)
    assert src2.reader.like(ContractReader).contracts(src2, paths) == got
    assert gitread.BLOB_READS == []  # stored contracts read no file
