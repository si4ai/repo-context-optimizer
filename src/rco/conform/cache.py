"""content-addressed result cache for verifier runs.

the key is (model hash, verifier version, flags). Only pass and counterexample
results are stored; a tool_error is never cached, so a missing binary or a crash
is retried. The cache lives under the repository's git directory, never in the
working tree. Any cache I/O error is ignored: the verifier runs instead.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from rco.core import reader, textio


def key(model: bytes, verifier_version: str, flags: list[str] | tuple[str, ...]) -> str:
    h = hashlib.sha256()
    h.update(model)
    h.update(b"\0")
    h.update(textio.encode_outside(verifier_version))
    h.update(b"\0")
    h.update(textio.encode_outside("\0".join(flags)))
    return h.hexdigest()


def cache_dir(repo: Path) -> Path | None:
    try:
        done = textio.run_outside(["git", "-C", str(repo), "rev-parse", "--git-common-dir"])
    except OSError:
        return None
    if done.returncode != 0:
        return None
    git_dir = Path(textio.decode_outside(done.stdout).strip())
    if not git_dir.is_absolute():
        git_dir = repo / git_dir
    return git_dir / "rco-conform-cache"


class ResultCache:
    """JSON files named by key. Disabled when the directory is None."""

    def __init__(self, directory: Path | None, enabled: bool = True) -> None:
        self.directory = directory if enabled else None

    def get(self, k: str) -> dict | None:
        if self.directory is None:
            return None
        try:
            data = json.loads(textio.decode_outside(reader.read_file(self.directory / f"{k}.json")))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or data.get("status") not in ("pass", "counterexample"):
            return None
        return data

    def put(self, k: str, value: dict) -> None:
        if self.directory is None or value.get("status") not in ("pass", "counterexample"):
            return
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            tmp = self.directory / f"{k}.tmp"
            textio.Output.write_file(tmp, textio.json_bytes(value, sort_keys=True))
            tmp.replace(self.directory / f"{k}.json")
        except OSError:
            pass
