#!/usr/bin/env python3
"""Auto-seed labels for previously unlabelled deterministic concepts.

Uses the same 532 already-labelled items (does not resample). Adds
provenance=auto labels from (1) an exact directory-name or file-stem
match against the concept's `names` hints, and (2) an import match
against the concept's `imports` hints. Only concepts with
detection=deterministic, status not dropped, scope not repo-local,
detector_round not later, and no existing labels of any provenance,
are seeded. Original judged and auto labels are left untouched, so
scores on the original concept ids stay comparable.

  python3 tools/concept_autoseed.py --clones CLONES [--dir DIR] [--write]

Without --write, prints a summary and a sample. With --write, updates
the label files in place and sets status=trained on seeded concepts.
Does not change corpus taxonomy_version (it may stay 1.0.0 while the
taxonomy is a 3.0.0 superset).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import concept_baseline as cb  # noqa: E402

DEFAULT_DIR = cb.DEFAULT_DIR


def seedable(tax: dict, labelled_ids: set[str]) -> list[dict]:
    out = []
    for c in tax["concepts"]:
        if c.get("status") == "dropped":
            continue
        if c.get("scope") == "repo-local":
            continue
        if c.get("detector_round") == "later":
            continue
        if c.get("detection") != "deterministic":
            continue
        if c["id"] in labelled_ids:
            continue
        out.append(c)
    return out


def labelled_concept_ids(labels: dict) -> set[str]:
    ids: set[str] = set()
    for lab in labels.values():
        for it in lab.get("items") or []:
            for c in it.get("concepts") or []:
                if c.get("id"):
                    ids.add(c["id"])
    return ids


def name_index(concepts: list[dict]) -> dict[str, list[str]]:
    idx: dict[str, list[str]] = defaultdict(list)
    for c in concepts:
        for n in c.get("names") or []:
            idx[n].append(c["id"])
    return dict(idx)


def import_index(concepts: list[dict]) -> dict[str, list[str]]:
    idx: dict[str, list[str]] = defaultdict(list)
    for c in concepts:
        for n in c.get("imports") or []:
            idx[n].append(c["id"])
    return dict(idx)


def module_files(all_files: list[str], mod_path: str) -> list[str]:
    prefix = mod_path.rstrip("/") + "/"
    return [f for f in all_files if f.startswith(prefix) or f == mod_path]


def run(dirpath: Path, clones: Path, write: bool) -> dict:
    tax, corpus, labels = cb.load(dirpath)
    already = labelled_concept_ids(labels)
    concepts = seedable(tax, already)
    nidx = name_index(concepts)
    iidx = import_index(concepts)
    repo_by = {r["id"]: r for r in corpus["repos"]}
    added_by_concept: dict[str, int] = defaultdict(int)
    added_by_reason: dict[str, int] = defaultdict(int)
    items_touched = 0
    sample: list[dict] = []

    for rid, lab in sorted(labels.items()):
        repo = repo_by[rid]
        clone = clones / rid
        if not clone.is_dir():
            raise SystemExit(f"missing clone: {clone}")
        sha = cb.git(clone, "rev-parse", "HEAD").strip()
        if sha != repo["sha"]:
            raise SystemExit(f"{rid}: clone HEAD {sha} != corpus {repo['sha']}")
        files = cb.code_files(clone)
        _edges, ext = cb.graph_and_externals(clone, files)
        for it in lab["items"]:
            kind, path = it["kind"], it["path"]
            hits: dict[str, str] = {}
            # name-stem, same rule as auto_concepts
            stem_hits = cb.auto_concepts(path, kind, nidx)
            for cid in stem_hits:
                hits[cid] = f"auto-seed: name stem matches {cid}"
            # imports
            if kind == "file":
                imps = ext.get(path, set())
            else:
                imps = set()
                for f in module_files(files, path):
                    imps |= ext.get(f, set())
            for imp in sorted(imps):
                for cid in iidx.get(imp, ()):
                    hits.setdefault(cid, f"auto-seed: import {imp} matches {cid}")
            have = {c["id"] for c in it.get("concepts") or []}
            new = []
            for cid, ev in hits.items():
                if cid in have:
                    continue
                new.append({"id": cid, "prov": "auto", "evidence": ev})
                added_by_concept[cid] += 1
                reason = ev.split(":", 1)[0]
                added_by_reason[ev.split(" ", 2)[1]] += 1  # name or import
            if not new:
                continue
            items_touched += 1
            for row in new:
                it["concepts"].append({"id": row["id"], "prov": "auto"})
                # keep a trace in the item evidence without dropping the judged note
                extra = row["evidence"]
                evs = it.get("evidence") or ""
                if extra not in evs:
                    it["evidence"] = (evs + "; " + extra).strip("; ")
                if len(sample) < 20:
                    sample.append({"repo": rid, "path": path, "kind": kind, **row})
        if write:
            (dirpath / "labels" / f"{rid}.json").write_text(
                json.dumps(lab, indent=1) + "\n", encoding="utf-8"
            )

    seeded_ids = sorted(added_by_concept)
    if write and seeded_ids:
        by = {c["id"]: c for c in tax["concepts"]}
        for cid in seeded_ids:
            if by[cid]["status"] == "untrained":
                by[cid]["status"] = "trained"
        (dirpath / "taxonomy.json").write_text(
            json.dumps(tax, indent=2) + "\n", encoding="utf-8"
        )

    return {
        "write": write,
        "seedable_concepts": len(concepts),
        "already_labelled_concepts": len(already),
        "concepts_seeded": len(seeded_ids),
        "labels_added": sum(added_by_concept.values()),
        "items_touched": items_touched,
        "by_concept": dict(sorted(added_by_concept.items(), key=lambda kv: (-kv[1], kv[0]))),
        "sample": sample,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--clones", type=Path, required=True)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    print(json.dumps(run(a.dir, a.clones, a.write), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
