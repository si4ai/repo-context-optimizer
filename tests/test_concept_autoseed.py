"""Policy checks for tools/concept_autoseed.py (no clones, no writes)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import concept_autoseed as ca  # noqa: E402


def test_seedable_skips_labelled_dropped_repo_local_later_and_non_deterministic():
    tax = {
        "concepts": [
            {"id": "keep.a", "status": "untrained", "detection": "deterministic"},
            {"id": "drop.b", "status": "dropped", "detection": "deterministic"},
            {
                "id": "local.c",
                "status": "untrained",
                "detection": "deterministic",
                "scope": "repo-local",
            },
            {
                "id": "later.d",
                "status": "untrained",
                "detection": "deterministic",
                "detector_round": "later",
            },
            {"id": "seeded.e", "status": "untrained", "detection": "seeded"},
            {"id": "nondet.f", "status": "untrained", "detection": "nondeterministic"},
            {"id": "already.g", "status": "trained", "detection": "deterministic"},
        ]
    }
    out = ca.seedable(tax, labelled_ids={"already.g"})
    assert [c["id"] for c in out] == ["keep.a"]


def test_labelled_concept_ids_reads_existing_labels_only():
    labels = {
        "repo": {
            "items": [
                {
                    "kind": "file",
                    "path": "a.py",
                    "concepts": [{"id": "se.metrics", "prov": "judged"}],
                },
                {
                    "kind": "module",
                    "path": "pkg",
                    "concepts": [{"id": "se.release", "prov": "auto"}],
                },
            ]
        }
    }
    assert ca.labelled_concept_ids(labels) == {"se.metrics", "se.release"}
