"""file and module item identifiers for rco concept classification."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Literal, Mapping, Sequence

from rco.core import textio
from rco.core.model import Module

ItemKind = Literal["file", "module"]


def _norm_path(path: str) -> str:
    return PurePosixPath(path.replace("\\", "/")).as_posix()


@dataclass(frozen=True)
class ConceptItem:
    """immutable file or module unit passed into concept signal extraction and scoring."""

    id: str
    kind: ItemKind
    paths: tuple[str, ...]
    text: str = ""
    content_sha: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id or not self.id.strip():
            raise ValueError("ConceptItem.id must be non-empty")
        if self.kind not in ("file", "module"):
            raise ValueError(f"ConceptItem.kind must be 'file' or 'module' (got {self.kind!r})")
        normed = tuple(sorted({_norm_path(p) for p in self.paths if p}))
        if not normed:
            raise ValueError("ConceptItem.paths must contain at least one path")
        object.__setattr__(self, "paths", normed)
        if not isinstance(self.metadata, dict):
            object.__setattr__(self, "metadata", dict(self.metadata))
        if not self.content_sha:
            h = hashlib.sha256()
            h.update(textio.encode_outside(self.kind))
            h.update(b"\0")
            h.update(textio.encode_outside(self.id))
            for p in normed:
                h.update(b"\0")
                h.update(textio.encode_outside(p))
            object.__setattr__(self, "content_sha", h.hexdigest())

    def member_paths(self) -> tuple[str, ...]:
        """sorted repo-relative member file paths belonging to this item."""
        return self.paths


def _sha_for_paths(paths: Sequence[str], blobs: Mapping[str, str] | None) -> str:
    if not blobs:
        return ""
    parts = [f"{p}:{blobs[p]}" for p in sorted(paths) if p in blobs]
    if not parts:
        return ""
    return hashlib.sha256(textio.encode_outside("\n".join(parts))).hexdigest()


def items_from_paths(
    paths: Sequence[str],
    *,
    blobs: Mapping[str, str] | None = None,
) -> tuple[ConceptItem, ...]:
    """build deterministic file-level ConceptItem records for sorted unique paths."""
    unique = sorted({_norm_path(p) for p in paths if p})
    out: list[ConceptItem] = []
    for path in unique:
        sha = blobs.get(path, "") if blobs else ""
        out.append(
            ConceptItem(
                id=path,
                kind="file",
                paths=(path,),
                content_sha=sha,
                metadata={"kind": "file", "paths": [path]},
            )
        )
    return tuple(out)


def items_from_modules(
    modules: Sequence[Module],
    *,
    blobs: Mapping[str, str] | None = None,
) -> tuple[ConceptItem, ...]:
    """build deterministic module-level ConceptItem records from rco Module objects."""
    out: list[ConceptItem] = []
    for mod in sorted(modules, key=lambda m: m.id):
        member_paths = tuple(sorted({_norm_path(p) for p in mod.files if p}))
        if not member_paths:
            continue
        sha = _sha_for_paths(member_paths, blobs)
        out.append(
            ConceptItem(
                id=mod.id,
                kind="module",
                paths=member_paths,
                content_sha=sha,
                metadata={"kind": "module", "module_id": mod.id, "paths": list(member_paths)},
            )
        )
    return tuple(out)
