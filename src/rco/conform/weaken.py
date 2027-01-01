"""Manifest weakenings against the base branch.

A weakening loosens what the manifest enforces: a mode drop (enforced to
shadow or legacy, shadow to legacy), a new bypass allowlist entry, or a
fingerprint change (a re-approved code fingerprint).
"""
from __future__ import annotations

from dataclasses import dataclass

from rco.conform.manifest import Manifest

RANK = {"enforced": 2, "shadow": 1, "legacy": 0}


@dataclass(frozen=True)
class ManifestWeakening:
    protocol: str
    kind: str
    before: str
    after: str

    def markdown(self) -> str:
        return f"- {self.protocol}: weakening {self.kind}: {self.before} -> {self.after}"

    def to_dict(self) -> dict:
        return {"protocol": self.protocol, "kind": self.kind, "before": self.before, "after": self.after}


def compare(base: Manifest | None, head: Manifest) -> list[ManifestWeakening]:
    if base is None:
        return []
    out: list[ManifestWeakening] = []
    for old in base.protocols:
        new = head.protocol(old.name)
        if new is None:
            if old.mode == "enforced":
                out.append(ManifestWeakening(old.name, "removed", "enforced", "absent"))
            continue
        if RANK[new.mode] < RANK[old.mode]:
            out.append(ManifestWeakening(old.name, "mode", old.mode, new.mode))
        old_allow = {e.path for e in old.bypass_allowlist}
        for entry in new.bypass_allowlist:
            if entry.path not in old_allow:
                out.append(ManifestWeakening(old.name, "allowlist", "absent", entry.path))
        if old.fingerprint and new.fingerprint != old.fingerprint:
            out.append(ManifestWeakening(old.name, "fingerprint", old.fingerprint, new.fingerprint or "absent"))
    return out
