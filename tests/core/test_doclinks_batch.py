"""Card 1599: doc mentions are read in one cache batch, and `diff --stale-docs` runs in one
facts scope, so the facts store is opened a few times, not once per file and cache call."""
from __future__ import annotations

import json
import sqlite3

from rco import cli
from rco.core import doclinks, fixture, gitread
from rco.core.doclinks import doc_mentions
from rco.core.reader import SqliteCache
from rco.store import facts

FILES = {
    "README.md": b"# tool\n\nRun `tool run --dry-run` first.\n",
    "tool/__init__.py": b"",
    "tool/cli.py": (b'"""The tool command line."""\nimport argparse\n\n\ndef make_parser():\n'
                    b'    p = argparse.ArgumentParser(prog="tool")\n'
                    b'    sub = p.add_subparsers(dest="cmd")\n'
                    b'    run = sub.add_parser("run", help="run it")\n'
                    b'    run.add_argument("--dry-run", action="store_true", help="print, do not write")\n'
                    b'    return p\n'),
    "docs/guide.md": b"# Guide\n\n## `tool run`\n\nUse `dry_run` or `--repo` here.\n",
}
for i in range(12):
    FILES[f"pkg/mod{i}.py"] = (f'"""Module {i}: see `tool run --dry-run` and `load_config_file`."""\n'
                               f"def f{i}():\n    '''Calls `tool show --repo`.'''\n    return {i}\n").encode()
    FILES[f"pkg/plain{i}.py"] = f"x{i} = {i}\n".encode()


def _repo(tmp_path):
    root, base = fixture.make_repo(tmp_path / "r", FILES)
    # the flag is removed, so --stale-docs looks up the doc spans that name it
    head = fixture.commit(root, {"tool/cli.py": FILES["tool/cli.py"].replace(
        b'"--dry-run"', b'"--plan"')})
    return root, base, head


def _count_cache_calls(monkeypatch):
    calls = {"get": 0, "put": 0}
    for name in ("get", "put"):
        orig = getattr(SqliteCache, name)

        def counted(self, *a, _n=name, _o=orig, **k):
            calls[_n] += 1
            return _o(self, *a, **k)
        monkeypatch.setattr(SqliteCache, name, counted)
    return calls


def _count_connects(monkeypatch):
    n = [0]
    orig = sqlite3.connect

    def connect(*a, **k):
        n[0] += 1
        return orig(*a, **k)
    monkeypatch.setattr(sqlite3, "connect", connect)
    return n


def test_doc_mentions_reads_the_cache_in_one_batch(tmp_path, monkeypatch):
    root, base, head = _repo(tmp_path)
    plain = {p: b for p, b in doclinks.doc_files(root, base).items()}
    expected = doc_mentions(plain)  # the same mentions, computed without the cache
    assert expected

    calls = _count_cache_calls(monkeypatch)
    with facts.scope():
        files = doclinks.doc_files(root, base)
        gitread.BLOB_READS.clear()
        cold = doc_mentions(files)
        cold_reads = len(gitread.BLOB_READS)
        cold_calls = dict(calls)
        calls.update(get=0, put=0)
        warm = doc_mentions(doclinks.doc_files(root, base))
        warm_reads = len(gitread.BLOB_READS) - cold_reads
        warm_calls = dict(calls)

    assert cold == expected and warm == expected
    assert cold_reads == len(plain)  # every doc and Python file, read once
    assert warm_reads == 0  # stored mentions: no blob is read again
    # one batch get, one batch put and one read-back on a cold run; one batch get when warm
    assert cold_calls == {"get": 2, "put": 1}
    assert warm_calls == {"get": 1, "put": 0}


def test_doc_mentions_keeps_the_rows_the_per_file_cache_wrote(tmp_path, monkeypatch):
    """The batch uses the same view, key parts and code as the per-file cached() call did."""
    from rco.core.doclinks.mentions import DOC_CODE
    from rco.core.views import DocReader
    root, base, head = _repo(tmp_path)
    with facts.scope():
        files = doclinks.doc_files(root, base)
        docs = files.reader.like(DocReader)
        for p in sorted(files):
            docs.cached("doc_mentions", [p, files.blob(p)],
                        lambda p=p: [doclinks._mention_obj(m)
                                     for m in doclinks._mentions_of(p, files[p])],
                        code=DOC_CODE)
        gitread.BLOB_READS.clear()
        calls = _count_cache_calls(monkeypatch)
        got = doc_mentions(doclinks.doc_files(root, base))
    assert gitread.BLOB_READS == [] and calls == {"get": 1, "put": 0}
    assert got == doc_mentions({p: b for p, b in doclinks.doc_files(root, base).items()})


def test_a_batch_put_is_one_transaction(tmp_path, monkeypatch):
    root, base, head = _repo(tmp_path)
    commits = [0]
    with facts.scope() as store:
        orig = store._tx

        def tx():
            commits[0] += 1
            return orig()
        monkeypatch.setattr(store, "_tx", tx)
        doc_mentions(doclinks.doc_files(root, base))
    assert commits[0] == 1


def _diff_stale(capsys, root, base, head):
    assert cli.main(["diff", base, head, "--repo", str(root), "--stale-docs", "--json"]) in (0, 1)
    return json.loads(capsys.readouterr().out)


def test_diff_stale_docs_opens_few_sqlite_connections(tmp_path, monkeypatch, capsys):
    root, base, head = _repo(tmp_path)
    n = _count_connects(monkeypatch)
    cold = _diff_stale(capsys, root, base, head)
    cold_n = n[0]
    n[0] = 0
    warm = _diff_stale(capsys, root, base, head)
    warm_n = n[0]
    assert warm == cold
    assert cold["stale_docs"], "the stale-docs path must run for the count to mean anything"
    assert cold_n <= 5, cold_n
    assert warm_n <= 5, warm_n
