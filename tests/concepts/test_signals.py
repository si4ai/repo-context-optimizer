"""tests for rco.concepts.signals."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import pytest

from rco.concepts.items import ConceptItem, items_from_paths
from rco.concepts.signals import RcoSignalAdapter, shape_tokens_from_nodes
from rco.core import gitread
from rco.core.reader import AbstractSource, BaseReader
from rco.core.sources import Sources


MULTI_LANG_FILES: dict[str, bytes] = {
    "src/app/auth.py": (
        b"import hashlib\n"
        b"from src.app.store import save_token\n\n"
        b"class AuthService:\n"
        b"    async def verify(self, token: str) -> bool:\n"
        b"        return bool(hashlib.sha256(token.encode()).hexdigest())\n"
    ),
    "src/app/store.py": (
        b"def save_token(token: str) -> None:\n"
        b"    pass\n"
    ),
    "svc/server.go": (
        b"package svc\n"
        b'import "net/http"\n'
        b"func ServeHTTP(w http.ResponseWriter, r *http.Request) {}\n"
    ),
    "web/client.ts": (
        b"import axios from 'axios';\n"
        b"export async function fetchUser(id: string) { return axios.get(id); }\n"
    ),
    "crates/core/lib.rs": (
        b"pub struct Cache {}\n"
        b"pub fn lookup(key: &str) -> bool { !key.is_empty() }\n"
    ),
    "db/migrations/001_users.sql": (
        b"CREATE TABLE users (id INT PRIMARY KEY, email TEXT);\n"
    ),
    "tests/test_auth.py": (
        b"def test_verify_ok():\n"
        b"    assert True\n"
    ),
}


class _CountingSource(AbstractSource):
    """in-memory AbstractSource counting exact read() calls per blob id."""

    kind = "memory"

    def __init__(self, blobs: Mapping[str, bytes]) -> None:
        self._blobs = dict(blobs)
        self.reads: dict[str, int] = {}

    def read(self, ids: Sequence[str]) -> dict[str, bytes]:
        out: dict[str, bytes] = {}
        for cid in ids:
            self.reads[cid] = self.reads.get(cid, 0) + 1
            out[cid] = self._blobs[cid]
        return out


def _make_counting_sources(files: Mapping[str, bytes]) -> tuple[Sources, _CountingSource]:
    ents: list[gitread.Entry] = []
    blob_bytes: dict[str, bytes] = {}
    for idx, (path, data) in enumerate(sorted(files.items()), start=1):
        bid = f"blob_{idx:04d}"
        ents.append(gitread.Entry(path=path, blob=bid, mode="100644"))
        blob_bytes[bid] = data
    src = _CountingSource(blob_bytes)
    sources = Sources(None, ents, reader=BaseReader(src))
    return sources, src


def test_signal_adapter_extracts_across_all_languages():
    adapter = RcoSignalAdapter(MULTI_LANG_FILES)
    items = items_from_paths(list(MULTI_LANG_FILES))
    signals = adapter.extract_signals(items)
    adapted = adapter.adapt_items(items)

    assert len(signals) == len(MULTI_LANG_FILES)
    assert len(adapted) == len(MULTI_LANG_FILES)

    by_id = {it.id: (it, sig) for it, sig in zip(adapted, signals)}
    py_item, py_sig = by_id["src/app/auth.py"]
    assert "langs=python" in py_item.text
    assert "AuthService" in py_item.text
    assert "shape:has_classes" in py_item.metadata["shape_tokens"]
    assert "shape:has_async" in py_item.metadata["shape_tokens"]
    assert py_sig["class_count"] >= 1.0

    go_item, go_sig = by_id["svc/server.go"]
    assert "langs=go" in go_item.text
    assert "ServeHTTP" in go_item.text
    assert go_sig["func_count"] >= 1.0

    ts_item, _ = by_id["web/client.ts"]
    assert "langs=js" in ts_item.text
    assert "fetchUser" in ts_item.text

    rs_item, _ = by_id["crates/core/lib.rs"]
    assert "langs=rust" in rs_item.text
    assert "lookup" in rs_item.text

    sql_item, sql_sig = by_id["db/migrations/001_users.sql"]
    assert "langs=sql" in sql_item.text
    assert "role:migrations" in sql_item.metadata["shape_tokens"]
    assert sql_sig["table_count"] >= 1.0

    test_item, test_sig = by_id["tests/test_auth.py"]
    assert test_sig["test_file_count"] == 1.0
    assert "role:tests" in test_item.metadata["shape_tokens"]


def test_single_blob_read_guarantee():
    sources, counter = _make_counting_sources(MULTI_LANG_FILES)
    adapter = RcoSignalAdapter(sources)
    items = items_from_paths(list(MULTI_LANG_FILES))

    # call every public FeatureAdapter method repeatedly
    for it in items:
        _ = adapter.to_text(it)
    _ = adapter.extract_signals(items)
    _ = adapter.adapt_items(items)
    _ = adapter.extract_signals(items)

    assert counter.reads, "expected source reads"
    duplicates = {bid: n for bid, n in counter.reads.items() if n > 1}
    assert not duplicates, f"blobs read more than once: {duplicates}"


@pytest.mark.parametrize("workers", [1, 4, 8])
def test_signal_adapter_byte_identical_across_worker_counts(workers: int):
    items = items_from_paths(list(MULTI_LANG_FILES))
    baseline_adapter = RcoSignalAdapter(MULTI_LANG_FILES)
    baseline_texts = tuple(baseline_adapter.to_text(it) for it in items)
    baseline_signals = baseline_adapter.extract_signals(items)

    sources, counter = _make_counting_sources(MULTI_LANG_FILES)
    adapter = RcoSignalAdapter(sources)

    def _run_one(it: ConceptItem) -> tuple[str, dict[str, float]]:
        return adapter.to_text(it), adapter.extract_signals([it])[0]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        got = list(pool.map(_run_one, items))

    assert tuple(t for t, _ in got) == baseline_texts
    assert [s for _, s in got] == baseline_signals
    assert all(n <= 1 for n in counter.reads.values())


@dataclass(frozen=True)
class _FakeHcItem:
    id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


def test_signal_adapter_preserves_external_item_type_contract():
    adapter = RcoSignalAdapter(MULTI_LANG_FILES)
    assert adapter.adapter_id == "rco_signals"
    ext_items = [_FakeHcItem(id="src/app/auth.py", text="", metadata={"path": "src/app/auth.py"})]
    adapted = adapter.adapt_items(ext_items)
    assert len(adapted) == 1
    assert isinstance(adapted[0], _FakeHcItem)
    assert adapted[0].id == "src/app/auth.py"
    assert "AuthService" in adapted[0].text
    assert adapted[0].metadata["adapter_id"] == "rco_signals"


def test_shape_tokens_from_nodes_empty_and_roles():
    toks = shape_tokens_from_nodes("cli/commands/run.py", [], ["click", "urllib3"], is_test=False)
    assert "role:cli" in toks
    assert "imp:click" in toks
    assert "imp:urllib3" in toks
