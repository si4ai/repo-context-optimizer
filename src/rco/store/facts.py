"""The per-file extract cache (card 1373).

One SQLite file per machine and user, shared by worktrees and bots on
that machine.
Entries are keyed on blob sha, path, extractor versions
and the symlink flag, and are write-once by content.
Per-checkout pointer, sha index and events stay in .rco/; this file
is not there.

The default path is $XDG_CACHE_HOME/rco/facts.db, or ~/.cache/rco/facts.db
when XDG_CACHE_HOME is unset. On nt it is %LOCALAPPDATA%/rco/facts.db.
RCO_FACTS_DB overrides the path. Commands create the file on first use
and only write facts they actually computed (lazy fill).
"""
from __future__ import annotations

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


def _extractors_key(extractors: tuple[tuple[str, str], ...]) -> str:
    return canonical_json([[a, b] for a, b in extractors]).decode("utf-8")


class FactsStore:
    """Write-once per-file nodes, WAL, one transaction per write."""

    def __init__(self, path: Path, timeout: float = 30.0) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(self.path), timeout=timeout, isolation_level=None,
                                   check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        with self._tx() as c:
            c.execute(SCHEMA_SQL)

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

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
