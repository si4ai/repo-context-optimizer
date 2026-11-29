"""The per-file extract cache and later pack layers (card 1373).

One SQLite file per machine and user, shared by worktrees and bots on
that machine.
Entries are keyed on the content of their inputs plus a version, and are
write-once by content.
Per-checkout pointer, sha index and events stay in .rco/; this file
is not there.

The default path is $XDG_CACHE_HOME/rco/facts.db, or ~/.cache/rco/facts.db
when XDG_CACHE_HOME is unset. On nt it is %LOCALAPPDATA%/rco/facts.db.
RCO_FACTS_DB overrides the path. Commands create the file on first use
and only write facts they actually computed (lazy fill).
A batch() holds one transaction so a cold fill is one commit, not one
commit per file.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterator

from rco.core.canon import canonical_json, node_from_obj, node_to_obj
from rco.core.model import Node
from rco.store import StoreConflict

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS file_facts (
    blob TEXT NOT NULL,
    path TEXT NOT NULL,
    extractors TEXT NOT NULL,
    link INTEGER NOT NULL,
    json BLOB NOT NULL,
    PRIMARY KEY (blob, path, extractors, link)
);
CREATE TABLE IF NOT EXISTS layer_facts (
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    json BLOB NOT NULL,
    PRIMARY KEY (kind, key)
);
"""

_current: ContextVar["FactsStore | None"] = ContextVar("rco_facts", default=None)


def default_path() -> Path:
    """The facts db path for this machine and user."""
    override = os.environ.get("RCO_FACTS_DB")
    if override:
        return Path(override)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "rco" / "facts.db"
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg) / "rco" / "facts.db"
    return Path.home() / ".cache" / "rco" / "facts.db"


def layer_key(*parts: object) -> str:
    """A stable sha256 of the key parts, for layer_facts.key."""
    return hashlib.sha256(canonical_json(parts)).hexdigest()


def _extractors_key(extractors: tuple[tuple[str, str], ...]) -> str:
    return canonical_json([[a, b] for a, b in extractors]).decode("utf-8")


class FactsStore:
    """Write-once facts, WAL, one transaction per write or per batch()."""

    def __init__(self, path: Path, timeout: float = 30.0) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._batch = 0
        self._db = sqlite3.connect(str(self.path), timeout=timeout, isolation_level=None,
                                   check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        with self._tx() as c:
            for stmt in SCHEMA_SQL.strip().split(";"):
                stmt = stmt.strip()
                if stmt:
                    c.execute(stmt)

    def close(self) -> None:
        self._db.close()

    def in_batch(self) -> bool:
        return self._batch > 0

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Hold one write transaction until the with-block exits."""
        with self._lock:
            started = self._batch == 0
            if started:
                self._db.execute("BEGIN IMMEDIATE")
            self._batch += 1
            try:
                yield
            except BaseException:
                if started:
                    self._db.execute("ROLLBACK")
                    self._batch = 0
                else:
                    self._batch -= 1
                raise
            else:
                self._batch -= 1
                if started:
                    self._db.execute("COMMIT")

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            started = self._batch == 0
            if started:
                self._db.execute("BEGIN IMMEDIATE")
                self._batch = 1
            try:
                yield self._db
            except BaseException:
                if started:
                    self._db.execute("ROLLBACK")
                    self._batch = 0
                raise
            else:
                if started:
                    self._db.execute("COMMIT")
                    self._batch = 0

    def get(self, blob: str, path: str, extractors: tuple[tuple[str, str], ...],
            link: bool) -> tuple[Node, ...] | None:
        key = _extractors_key(extractors)
        with self._lock:
            row = self._db.execute(
                "SELECT json FROM file_facts WHERE blob=? AND path=? AND extractors=? AND link=?",
                (blob, path, key, int(link))).fetchone()
        if row is None:
            return None
        return tuple(node_from_obj(n) for n in json.loads(bytes(row[0])))

    def put(self, blob: str, path: str, extractors: tuple[tuple[str, str], ...],
            link: bool, nodes: tuple[Node, ...]) -> None:
        key = _extractors_key(extractors)
        b = canonical_json([node_to_obj(n) for n in nodes])
        with self._tx() as c:
            row = c.execute(
                "SELECT json FROM file_facts WHERE blob=? AND path=? AND extractors=? AND link=?",
                (blob, path, key, int(link))).fetchone()
            if row is None:
                c.execute(
                    "INSERT INTO file_facts(blob, path, extractors, link, json) VALUES (?,?,?,?,?)",
                    (blob, path, key, int(link), b))
            elif bytes(row[0]) != b:
                raise StoreConflict(f"file facts {blob} {path}: different content")

    def get_layer(self, kind: str, key: str) -> bytes | None:
        with self._lock:
            row = self._db.execute(
                "SELECT json FROM layer_facts WHERE kind=? AND key=?",
                (kind, key)).fetchone()
        return None if row is None else bytes(row[0])

    def put_layer(self, kind: str, key: str, payload: bytes) -> None:
        with self._tx() as c:
            row = c.execute(
                "SELECT json FROM layer_facts WHERE kind=? AND key=?",
                (kind, key)).fetchone()
            if row is None:
                c.execute(
                    "INSERT INTO layer_facts(kind, key, json) VALUES (?,?,?)",
                    (kind, key, payload))
            elif bytes(row[0]) != payload:
                raise StoreConflict(f"layer facts {kind} {key}: different content")


def open_facts_store() -> FactsStore:
    return FactsStore(default_path())


def active() -> FactsStore | None:
    return _current.get()


@contextmanager
def scope(store: FactsStore | None = None) -> Iterator[FactsStore]:
    """
    Bind a facts store until the with-block exits.

    Opens the default if none is given.
    """
    own = store is None
    s = open_facts_store() if own else store
    token = _current.set(s)
    try:
        yield s
    finally:
        _current.reset(token)
        if own:
            s.close()


def cached_layer(kind: str, key: str, compute):
    """compute(), or the stored json for kind/key, while a facts scope is active."""
    store = active()
    if store is not None:
        hit = store.get_layer(kind, key)
        if hit is not None:
            return json.loads(bytes(hit))
    value = compute()
    if store is not None:
        try:
            store.put_layer(kind, key, canonical_json(value))
        except StoreConflict:
            hit = store.get_layer(kind, key)
            if hit is not None:
                return json.loads(bytes(hit))
            raise
    return value
