"""Card 1601: the four remaining per-file cache loops (doc_refs sections, file_tokens,
readers_in_dir, prefetch_parse) ask the facts cache in one batch, with the same keys and
the same output as the per-file calls, and the single-item stored() is gone."""
from __future__ import annotations

import ast
import sqlite3
from pathlib import Path

from rco.ci import nodes
from rco.core import doclinks, fixture, gitread, record, textio
from rco.core.doclinks import sections
from rco.core.forest_model import estimate_tokens
from rco.core.reader import BaseReader, GitSource, SqliteCache
from rco.core.sources import Sources
from rco.core.views import DocReader, TokenReader
from rco.store import facts

B = chr(96)
DOCS = {
    "README.md": b"# tool\n\n## Start\n\ntext\n\n## More\n\ntext\n",
    "tool/__init__.py": b"",
    "tool/cli.py": b"def main():\n    return 1\n",
}
for i in range(12):
    DOCS[f"docs/page{i}.md"] = (f"# Page {i}\n\n## A\n\ntext\n\n## B\n\n{B}tool run{B}\n\n"
                               f"## C\n\nend\n").encode()
    DOCS[f"pkg/mod{i}.py"] = f'"""Module {i}."""\nx{i} = {i}\n'.encode()
DOCS["pkg/copy0.py"] = DOCS["pkg/mod0.py"]  # the same blob under two paths


def _counts(monkeypatch):
    n = {"connect": 0, "get": 0, "put": 0}
    orig = sqlite3.connect

    def connect(*a, **k):
        n["connect"] += 1
        return orig(*a, **k)
    monkeypatch.setattr(sqlite3, "connect", connect)
    for name in ("get", "put"):
        o = getattr(SqliteCache, name)

        def counted(self, *a, _n=name, _o=o, **k):
            n[_n] += 1
            return _o(self, *a, **k)
        monkeypatch.setattr(SqliteCache, name, counted)
    return n


def _reset(n):
    n.update(connect=0, get=0, put=0)


# --- 1. doc_refs sections -------------------------------------------------------------

def _docs_of(files):
    return [p for p in sorted(files) if doclinks.is_doc_path(p)]


def _plain_sections(root, sha, docs):
    plain = {p: b for p, b in doclinks.doc_files(root, sha, flag_text=True).items()}
    return [s for p in docs for s in sections(p, textio.decode_outside(plain[p]))]


def test_doc_refs_sections_are_read_in_one_batch(tmp_path, monkeypatch):
    root, sha = fixture.make_repo(tmp_path / "r", DOCS)
    docs = _docs_of(doclinks.doc_files(root, sha, flag_text=True))
    expected = _plain_sections(root, sha, docs)
    n = _counts(monkeypatch)
    with facts.scope():
        files = doclinks.doc_files(root, sha, flag_text=True)
        gitread.BLOB_READS.clear()
        cold = doclinks._sections_all(files, docs)
        cold_n, cold_reads = dict(n), len(gitread.BLOB_READS)
        _reset(n)
        warm = doclinks._sections_all(doclinks.doc_files(root, sha, flag_text=True), docs)
        warm_n, warm_reads = dict(n), len(gitread.BLOB_READS) - cold_reads
    assert cold == expected and warm == expected
    assert len(docs) >= 13
    assert cold_reads == len(docs) and warm_reads == 0
    assert cold_n["get"] == 2 and cold_n["put"] == 1, cold_n  # one batch get, put, read-back
    assert warm_n["get"] == 1 and warm_n["put"] == 0, warm_n


def test_doc_sections_keep_the_rows_the_per_doc_cache_wrote(tmp_path, monkeypatch):
    """Same view, key parts and code as the per-doc cached() call."""
    root, sha = fixture.make_repo(tmp_path / "r", DOCS)
    with facts.scope():
        files = doclinks.doc_files(root, sha, flag_text=True)
        docs = _docs_of(files)
        d = files.reader.like(DocReader)
        for p in docs:
            d.cached("doc_sections", [p, files.blob(p)],
                     lambda p=p: [[s.start, s.end] for s in sections(p, textio.decode_outside(files[p]))],
                     code=(doclinks.__name__,))
        gitread.BLOB_READS.clear()
        n = _counts(monkeypatch)
        got = doclinks._sections_all(doclinks.doc_files(root, sha, flag_text=True), docs)
    assert gitread.BLOB_READS == [] and n["get"] == 1 and n["put"] == 0
    assert got == _plain_sections(root, sha, docs)


def _cli_doc_refs(root):
    import json
    import os
    import subprocess
    import sys
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
    r = subprocess.run([sys.executable, "-m", "rco", "map", "--repo", str(root), "--doc-refs"],
                       capture_output=True, env=env, check=True)
    return json.loads(r.stdout)


def test_doc_refs_report_is_unchanged(tmp_path):
    """The doc-refs sections count matches the sections computed from plain bytes."""
    root, sha = fixture.make_repo(tmp_path / "r", DOCS)
    got = _cli_doc_refs(root)
    docs = _docs_of(doclinks.doc_files(root, sha, flag_text=True))
    assert got["coverage"]["sections"]["total"] == len(_plain_sections(root, sha, docs))
    assert got == _cli_doc_refs(root)


# --- 2. file_tokens -------------------------------------------------------------------

def _tokens(paths_bytes, paths):
    return sum(estimate_tokens(textio.decode_outside(paths_bytes[p])) for p in paths)


def test_file_tokens_reads_the_cache_in_one_batch(tmp_path, monkeypatch):
    root, sha = fixture.make_repo(tmp_path / "r", DOCS)
    paths = sorted(DOCS)
    expected = (_tokens(DOCS, paths), len(paths))
    n = _counts(monkeypatch)
    cold = record.file_tokens(root, sha, paths)
    cold_n = dict(n)
    _reset(n)
    warm = record.file_tokens(root, sha, paths)
    warm_n = dict(n)
    assert cold == warm == expected
    assert cold_n["connect"] <= 3 and cold_n["get"] == 2 and cold_n["put"] == 2, cold_n
    assert warm_n["connect"] <= 1 and warm_n["get"] == 1 and warm_n["put"] == 0, warm_n


def test_file_tokens_keeps_the_rows_the_per_blob_cache_wrote(tmp_path, monkeypatch):
    root, sha = fixture.make_repo(tmp_path / "r", DOCS)
    paths = sorted(DOCS)
    ents = {e.path: e for e in gitread.ls_tree(root, sha)}
    reader = TokenReader(GitSource(root))
    for p in paths:
        blob = ents[p].blob
        reader.cached("file_tokens", [blob],
                      lambda blob=blob: estimate_tokens(textio.decode_outside(reader.read([blob])[blob])),
                      code=("rco.core.forest_model",))
    gitread.BLOB_READS.clear()
    n = _counts(monkeypatch)
    got = record.file_tokens(root, sha, paths)
    assert gitread.BLOB_READS == [] and n["get"] == 1 and n["put"] == 0
    assert got == (_tokens(DOCS, paths), len(paths))


# --- 3. readers_in_dir ----------------------------------------------------------------

SHARED = {"README.md": b"# root\n", "docs/README.md": b"# docs\n", "pkg/__init__.py": b""}
for i in range(10):
    SHARED[f"tests/test_root{i}.py"] = b"def test_a():\n    open('README.md')\n"
    SHARED[f"tests/test_docs{i}.py"] = b"def test_b():\n    open('docs/README.md')\n"
    SHARED[f"tests/test_bare{i}.py"] = b"def test_c():\n    print('README.md')\n"


def _readers(root, sha):
    from rco.ci.affected import _readers_by_tokens
    ents = list(gitread.ls_tree(root, sha))
    src = Sources(root, [e for e in ents if e.path.endswith(".py")])
    return _readers_by_tokens(["README.md", "docs/README.md"], [src], [e.path for e in ents])


def test_readers_in_dir_checks_are_read_in_one_batch(tmp_path, monkeypatch):
    root, sha = fixture.make_repo(tmp_path / "r", SHARED)
    n = _counts(monkeypatch)
    cold = _readers(root, sha)
    cold_n = dict(n)
    _reset(n)
    warm = _readers(root, sha)
    assert cold == warm
    assert cold["docs/README.md"] == tuple(f"tests/test_docs{i}.py" for i in range(10))
    # cold: name runs (get, put, read-back) and the directory checks (get, put, read-back)
    assert cold_n["get"] <= 6 and cold_n["put"] <= 6 and cold_n["connect"] <= 9, cold_n


def test_readers_in_dir_keeps_the_rows_the_per_pair_cache_wrote(tmp_path):
    from rco.ci.affected import _in_dir_names
    root, sha = fixture.make_repo(tmp_path / "r", SHARED)
    ents = list(gitread.ls_tree(root, sha))
    src = Sources(root, [e for e in ents if e.path.endswith(".py")])
    for path in src:
        for p in ("README.md", "docs/README.md"):
            if "/" not in p:
                continue
            src.reader.cached("readers_in_dir", [path, src.blob(path), p],
                              lambda path=path, p=p: _in_dir_names(path, src[path], p),
                              code=("rco.ci.affected", "rco.ci.nodes"))
    expect = _readers(root, sha)
    root2, sha2 = fixture.make_repo(tmp_path / "r2", SHARED)
    assert _readers(root2, sha2) == expect


# --- 4. prefetch_parse ----------------------------------------------------------------

def test_prefetch_parse_asks_the_store_once(tmp_path, monkeypatch):
    root, sha = fixture.make_repo(tmp_path / "r", DOCS)
    pys = [e for e in gitread.ls_tree(root, sha) if e.path.endswith(".py")]
    n = _counts(monkeypatch)
    with facts.scope():
        s = Sources(root, pys)
        nodes.prefetch_parse(s, list(s), None)
        cold_n, fetched = dict(n), len(s._data)
        for p in list(s):
            nodes.parse_in(s, p)
        _reset(n)
        s2 = Sources(root, pys)
        nodes.prefetch_parse(s2, list(s2), None)
        warm_n, fetched2 = dict(n), len(s2._data)
    assert len(pys) >= 13
    assert fetched == len(pys) and fetched2 == 0
    assert cold_n["get"] == 1 and warm_n["get"] == 1, (cold_n, warm_n)


# --- 5. the single-item trap ----------------------------------------------------------

SRC = Path(__file__).resolve().parent.parent / "src" / "rco"


def _reader_calls(name):
    out = []
    for p in sorted(SRC.rglob("*.py")):
        t = ast.parse(p.read_text(encoding="utf-8"))
        parents = {c: q for q in ast.walk(t) for c in ast.iter_child_nodes(q)}
        for c in ast.walk(t):
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == name \
                    and ast.unparse(c.func.value) != "memo":
                looped, q = False, c
                while q in parents:
                    q = parents[q]
                    looped |= isinstance(q, (ast.For, ast.While, ast.ListComp, ast.SetComp,
                                             ast.DictComp, ast.GeneratorExp))
                out.append((p.relative_to(SRC).as_posix(), c.lineno, looped))
    return out


def test_single_item_stored_is_retired():
    assert not hasattr(BaseReader, "stored")
    assert _reader_calls("stored") == []


def test_no_single_item_cached_call_inside_a_loop():
    bad = [(f, ln) for f, ln, looped in _reader_calls("cached") if looped]
    assert not bad, f"ask the cache once per batch with views()/get()/missing(), not cached() in a loop: {bad}"


def test_missing_returns_the_items_the_cache_lacks(tmp_path):
    root, sha = fixture.make_repo(tmp_path / "r", DOCS)
    with facts.scope():
        s = Sources(root, [e for e in gitread.ls_tree(root, sha)])
        r = s.reader.like(TokenReader)
        parts = {p: [s.blob(p)] for p in sorted(s)}
        assert r.missing("file_tokens", parts) == list(parts)
        r.views("file_tokens", {p: parts[p] for p in list(parts)[:3]}, lambda p: 1)
        assert r.missing("file_tokens", parts) == list(parts)[3:]
