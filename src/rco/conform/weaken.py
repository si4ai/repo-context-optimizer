"""Manifest weakenings against the base branch.

A weakening loosens what the manifest enforces: a mode drop (enforced to
shadow or legacy, shadow to legacy), a new bypass allowlist entry, a
fingerprint change (a re-approved code fingerprint), a lowered edge coverage
floor, disabling uncovered-edge gating, or removing/changing a contract.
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
        if old.min_edge_coverage is not None:
            if new.min_edge_coverage is None or new.min_edge_coverage < old.min_edge_coverage:
                out.append(ManifestWeakening(
                    old.name, "min_edge_coverage", f"{old.min_edge_coverage}",
                    "absent" if new.min_edge_coverage is None else f"{new.min_edge_coverage}",
                ))
        if old.gate_uncovered_edges and not new.gate_uncovered_edges:
            out.append(ManifestWeakening(old.name, "gate_uncovered_edges", "true", "false"))
    for old_c in base.contracts:
        new_c = head.contract(old_c.name)
        if new_c is None:
            out.append(ManifestWeakening(old_c.protocol, "contract_removed", old_c.name, "absent"))
        elif new_c.version != old_c.version:
            out.append(ManifestWeakening(old_c.protocol, "contract_version", old_c.version, new_c.version))
    return out
