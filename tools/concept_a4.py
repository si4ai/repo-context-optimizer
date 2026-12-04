#!/usr/bin/env python3
"""A/B arm A4 for card 1443 (rco-concept-ab-a4), on the card 1377 harness.

A4 labels each function and class node, rolls the node labels up to the
labelled file or module, and (A4p) spreads node labels one hop along the
call graph. It is compared with the current best arm (A3: file-level
model or names, chosen per concept) on the same validation split, with
the same keep rule. Held-out is scored only if an A4 arm is kept.
Standard library only. No LLM. Seed 0.

  python3 tools/concept_a4.py extract-nodes --clones CLONES [--dir DIR] [--out NODES]
  python3 tools/concept_a4.py run   --nodes NODES [--dir DIR] [--out RUN]

Node text: the node's name, argument names, docstring first line and the
names it calls, split into lowercase tokens (no path: the path signal is
already in names and in the file model). Node training labels are the
labels of the item the node belongs to (a file item's own nodes; a module
item's member files' nodes), capped per item at NODE_CAP nodes picked by
a sha256 order.

Node score per concept: the larger of the node model probability and the
names keyword hit on the node's name tokens (NAMES_NODE_HIT). Roll-up: the
mean of the TOP_K largest node scores of the item. One-hop spread (A4p):
score = (1 - ALPHA) * own + ALPHA * mean(neighbour own scores), where the
neighbours are callees resolved by simple name inside the repo (names with
more than MAX_RESOLVE definitions are skipped) and the callers of the node.

The per-concept choice extends A3: names, the file model, or the rolled-up
nodes, whichever wins on validation F1; ties go to the simpler side, in
that order. All constants are fixed before any score was read.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import concept_ab as ab  # noqa: E402
import concept_baseline as cb  # noqa: E402
import concept_train as ct  # noqa: E402

SEED = 0
NODE_CAP = 60
TOP_K = 3
ALPHA = 0.5
MAX_RESOLVE = 3
NAMES_NODE_HIT = 0.6
MAX_DOC = 160

_JS_KW = {"if", "for", "while", "switch", "catch", "function", "return", "typeof", "new",
          "await", "async", "super", "constructor", "import", "require", "else", "do", "try",
          "with", "delete", "void", "yield", "in", "of", "case", "throw", "func", "go", "defer",
          "make", "len", "append", "cap", "panic", "recover", "range", "map", "chan", "select"}


def _first_line(doc: str) -> str:
    doc = (doc or "").strip()
    return doc.splitlines()[0][:MAX_DOC] if doc else ""


# ---------------------------------------------------------------- python nodes

def _py_calls(body: ast.AST) -> list[str]:
    names: list[str] = []
    for n in ast.walk(body):
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name):
                names.append(f.id)
            elif isinstance(f, ast.Attribute):
                names.append(f.attr)
    return names


def _py_args(fn: ast.AST) -> list[str]:
    a = fn.args  # type: ignore[attr-defined]
    out = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]
    if a.vararg:
        out.append(a.vararg.arg)
    if a.kwarg:
        out.append(a.kwarg.arg)
    return [x for x in out if x not in ("self", "cls")]


def py_nodes(src: str) -> list[dict]:
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        return []
    out: list[dict] = []

    def add(n, qual, kind, extra_names):
        calls = _py_calls(n)
        out.append({"name": n.name, "qual": qual, "kind": kind,
                    "args": _py_args(n) if kind != "class" else [],
                    "doc": _first_line(ast.get_docstring(n) or ""),
                    "calls": sorted(set(calls)), "extra": extra_names})

    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            add(n, n.name, "function", [])
        elif isinstance(n, ast.ClassDef):
            bases = [b.id if isinstance(b, ast.Name) else getattr(b, "attr", "") for b in n.bases]
            # the class node: name, bases, docstring; calls only outside methods
            body_calls: list[str] = []
            for m in n.body:
                if not isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    body_calls.extend(_py_calls(m))
            out.append({"name": n.name, "qual": n.name, "kind": "class", "args": [],
                        "doc": _first_line(ast.get_docstring(n) or ""),
                        "calls": sorted(set(body_calls)), "extra": [b for b in bases if b]})
            for m in n.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    add(m, f"{n.name}.{m.name}", "method", [])
    return out


# ---------------------------------------------------------------- js / go nodes

_JS_DEF = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\s*\*?\s*(?P<f>[A-Za-z_$][\w$]*)\s*\((?P<fa>[^)]*)\)"
    r"|class\s+(?P<c>[A-Za-z_$][\w$]*)"
    r"|(?:const|let|var)\s+(?P<v>[A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?(?:function\b[^(]*\((?P<va>[^)]*)\)|\((?P<va2>[^)]*)\)\s*=>|(?P<va3>[A-Za-z_$][\w$]*)\s*=>))",
    re.M)
_GO_DEF = re.compile(
    r"^func\s+(?:\((?P<recv>[^)]*)\)\s*)?(?P<f>[A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\((?P<fa>[^)]*)\)"
    r"|^type\s+(?P<t>[A-Za-z_]\w*)\s+(?:struct|interface)\b",
    re.M)
_CALL = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\(")
_ARGNAME = re.compile(r"[A-Za-z_$][\w$]*")


def _comment_above(lines: list[str], i: int) -> str:
    j = i - 1
    buf: list[str] = []
    while j >= 0 and j >= i - 8:
        s = lines[j].strip()
        if s.startswith(("//", "*", "/*", "/**")):
            t = s.lstrip("/*").strip()
            if t and not t.startswith("@"):
                buf.insert(0, t)
            j -= 1
            continue
        break
    return _first_line(" ".join(buf))


def regex_nodes(src: str, lang: str) -> list[dict]:
    rx = _GO_DEF if lang == "go" else _JS_DEF
    lines = src.splitlines()
    starts: list[tuple[int, dict]] = []
    line_of = [0]
    for ln in lines:
        line_of.append(line_of[-1] + len(ln) + 1)
    import bisect
    for m in rx.finditer(src):
        i = bisect.bisect_right(line_of, m.start()) - 1
        if lang == "go":
            if m.group("t"):
                name, kind, args, extra = m.group("t"), "class", [], []
            else:
                name, kind = m.group("f"), ("method" if m.group("recv") else "function")
                args = [a.split()[0] for a in (m.group("fa") or "").split(",") if a.strip()]
                extra = _ARGNAME.findall(m.group("recv") or "")[-1:]
        else:
            if m.group("c"):
                name, kind, args, extra = m.group("c"), "class", [], []
            else:
                name = m.group("f") or m.group("v")
                raw = m.group("fa") or m.group("va") or m.group("va2") or m.group("va3") or ""
                args = _ARGNAME.findall(raw)
                kind, extra = "function", []
        starts.append((i, {"name": name, "qual": name, "kind": kind, "args": args[:8],
                           "doc": _comment_above(lines, i), "extra": extra}))
    out = []
    for k, (i, node) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        body = "\n".join(lines[i + 1:end])
        calls = {c for c in _CALL.findall(body) if c not in _JS_KW and c != node["name"]}
        node["calls"] = sorted(calls)
        out.append(node)
    return out


def file_nodes(path: str, src: str) -> list[dict]:
    if path.endswith(".py"):
        return py_nodes(src)
    if path.endswith(".go"):
        return regex_nodes(src, "go")
    return regex_nodes(src, "js")


def node_tokens(n: dict) -> list[str]:
    bag: list[str] = [n["kind"]]
    bag.extend(ct._tok_word(n["name"]))
    for a in n.get("args") or []:
        bag.extend(ct._tok_word(a))
    for e in n.get("extra") or []:
        bag.extend(ct._tok_word(e))
    bag.extend(ct._tok_word(n.get("doc") or ""))
    for c in (n.get("calls") or [])[:40]:
        bag.extend(ct._tok_word(c))
    return bag


def extract_nodes(dirpath: Path, clones: Path) -> dict:
    tax, corpus, labels = cb.load(dirpath)
    repos_out = {}
    for r in corpus["repos"]:
        rid = r["id"]
        clone = clones / rid
        head = cb.git(clone, "rev-parse", "HEAD").strip()
        if head != r["sha"]:
            raise SystemExit(f"{rid}: checkout is at {head}, corpus pins {r['sha']}")
        files = cb.code_files(clone)
        per_file = {}
        for f in files:
            nodes = file_nodes(f, cb.read(clone, f))
            if nodes:
                per_file[f] = [{"qual": n["qual"], "name": n["name"], "kind": n["kind"],
                                "tokens": node_tokens(n), "calls": n["calls"]} for n in nodes]
        repos_out[rid] = {"sha": r["sha"], "split": r["split"], "layout": r["layout"],
                          "n_files": len(files), "files": per_file}
    return {"version": "1.0.0", "seed": SEED, "corpus_version": corpus["version"], "repos": repos_out}


# ---------------------------------------------------------------- graph

def build_graph(repo: dict) -> tuple[list[tuple[str, str]], dict[int, list[int]]]:
    """node ids (file, qual) and one-hop neighbours (callees resolved by name, and callers)."""
    ids: list[tuple[str, str]] = []
    calls_of: list[list[str]] = []
    by_name: dict[str, list[int]] = defaultdict(list)
    for f in sorted(repo["files"]):
        for n in repo["files"][f]:
            idx = len(ids)
            ids.append((f, n["qual"]))
            calls_of.append(n["calls"])
            by_name[n["name"]].append(idx)
    nb: dict[int, set[int]] = defaultdict(set)
    for i, calls in enumerate(calls_of):
        for c in calls:
            targets = by_name.get(c) or []
            if not targets or len(targets) > MAX_RESOLVE:
                continue
            for j in targets:
                if j != i:
                    nb[i].add(j)
                    nb[j].add(i)
    return ids, {i: sorted(s) for i, s in nb.items()}


def item_files(item_kind: str, item_path: str, repo: dict, all_files: list[str]) -> list[str]:
    if item_kind == "file":
        return [item_path]
    return [f for f in all_files if str(PurePosixPath(f).parent) == item_path]


def cap_order(rid: str, f: str, qual: str) -> str:
    return hashlib.sha256(f"{SEED}\0{rid}\0{f}\0{qual}".encode()).hexdigest()


# ---------------------------------------------------------------- node model

def _fit_one(args):
    xs_s, ys, d, l2, wp, wn, epochs, step = args
    n = len(xs_s)
    w = [0.0] * d
    b = 0.0
    for _ in range(epochs):
        gw = [0.0] * d
        gb = 0.0
        for x, y in zip(xs_s, ys):
            p = ct._sigmoid(ct._dot_sparse(w, x) + b)
            err = (p - y) * (wp if y == 1 else wn)
            for i, xi in x:
                gw[i] += err * xi
            gb += err
        inv_n = 1.0 / n
        for i in range(d):
            w[i] -= step * (gw[i] * inv_n + l2 * w[i])
        b -= step * (gb * inv_n)
    return [round(v, 8) for v in w], round(b, 8)


def fit_node_model(train_nodes: list[dict], l2: float, workers: int) -> dict:
    """same math as concept_ab.fit_ovr_weighted (balanced), fitted per concept in parallel."""
    vocab, idf = ct.build_vocab(train_nodes)
    vindex = {t: i for i, t in enumerate(vocab)}
    xs_s = [ct._sparse(ct.vectorize(n["tokens"], vindex, idf)) for n in train_nodes]
    pos: Counter[str] = Counter()
    for n in train_nodes:
        pos.update(n["concepts"])
    concepts = sorted(pos)
    jobs = []
    for cid in concepts:
        ys = [1 if cid in n["concepts"] else 0 for n in train_nodes]
        wts = ab.example_weights(ys, ab.WEIGHT_BALANCED)
        assert wts is not None
        jobs.append((xs_s, ys, len(vocab), l2, wts[0], wts[1], ct.EPOCHS, ct.LR_STEP))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        fitted = list(ex.map(_fit_one, jobs))
    return {"version": "1.0.0", "algorithm": "tfidf-ovr-lr-node", "seed": SEED, "l2": l2,
            "min_df": ct.MIN_DF, "max_vocab": ct.MAX_VOCAB, "epochs": ct.EPOCHS, "lr": ct.LR_STEP,
            "n_train_nodes": len(train_nodes), "node_cap": NODE_CAP,
            "vocab": vocab, "idf": [round(v, 8) for v in idf], "concepts": concepts,
            "weights": {c: w for c, (w, _) in zip(concepts, fitted)},
            "bias": {c: b for c, (_, b) in zip(concepts, fitted)}}


def predict_nodes(model: dict, token_lists: list[list[str]]) -> list[dict[str, float]]:
    vindex = {t: i for i, t in enumerate(model["vocab"])}
    idf = model["idf"]
    W = model["weights"]
    B = model["bias"]
    out = []
    for toks in token_lists:
        x = ct._sparse(ct.vectorize(toks, vindex, idf))
        out.append({c: ct._sigmoid(ct._dot_sparse(W[c], x) + B[c]) for c in model["concepts"]})
    return out


def names_node(name: str, nidx: dict[str, list[str]]) -> set[str]:
    found: set[str] = set()
    for t in ct._tok_word(name):
        found.update(nidx.get(t, ()))
    return found


# ---------------------------------------------------------------- per-repo node scores

class RepoNodes:
    def __init__(self, rid: str, repo: dict):
        self.rid = rid
        self.repo = repo
        self.ids, self.nb = build_graph(repo)
        self.index = {k: i for i, k in enumerate(self.ids)}
        self.files = sorted(repo["files"])
        self.all_files: list[str] = []
        self.node_of = {}
        for f in self.files:
            for n in repo["files"][f]:
                self.node_of[(f, n["qual"])] = n

    def own_scores(self, model: dict, nidx) -> list[dict[str, float]]:
        toks = [self.node_of[k]["tokens"] for k in self.ids]
        probs = predict_nodes(model, toks)
        out = []
        for k, p in zip(self.ids, probs):
            s = dict(p)
            for c in names_node(self.node_of[k]["name"], nidx):
                s[c] = max(s.get(c, 0.0), NAMES_NODE_HIT)
            out.append(s)
        return out

    def spread(self, own: list[dict[str, float]]) -> list[dict[str, float]]:
        out = []
        for i, s in enumerate(own):
            nbs = self.nb.get(i) or []
            if not nbs:
                out.append(dict(s))
                continue
            agg: dict[str, float] = defaultdict(float)
            for j in nbs:
                for c, v in own[j].items():
                    agg[c] += v
            keys = set(s) | set(agg)
            out.append({c: (1 - ALPHA) * s.get(c, 0.0) + ALPHA * agg.get(c, 0.0) / len(nbs) for c in keys})
        return out


def rollup(scores: list[dict[str, float]], idxs: list[int]) -> dict[str, float]:
    if not idxs:
        return {}
    cs = set()
    for i in idxs:
        cs |= set(scores[i])
    out = {}
    for c in sorted(cs):
        vals = sorted((scores[i].get(c, 0.0) for i in idxs), reverse=True)[:TOP_K]
        out[c] = sum(vals) / len(vals)
    return out


# ---------------------------------------------------------------- run

def item_node_idxs(rn: RepoNodes, kind: str, path: str, code_files: list[str]) -> list[int]:
    fs = item_files(kind, path, rn.repo, code_files)
    out = []
    for f in fs:
        for n in rn.repo["files"].get(f, []):
            out.append(rn.index[(f, n["qual"])])
    return out


def pick_threshold(gold, scores, concepts) -> float:
    ids = ab.ev_ids_of(gold, concepts)
    return max(ct.THRESHOLDS, key=lambda t: (cb.evaluate(gold, scores, t, ids)["micro"]["f1"], -t))


def three_way_choice(val_gold, sources: dict[str, tuple[dict, float]], concepts) -> dict[str, str]:
    order = ["names", "model", "nodes"]
    evs = {k: ab.evaluate_split(val_gold, sc, th, concepts) for k, (sc, th) in sources.items()}
    ids = ab.ev_ids_of(val_gold, concepts)
    choice = {}
    for cid in ids:
        best = "names"
        best_f = ab.per_concept_f1(evs["names"], cid)
        for k in order[1:]:
            f = ab.per_concept_f1(evs[k], cid)
            if f > best_f:
                best, best_f = k, f
        choice[cid] = best
    return choice


def apply_three(sources: dict[str, tuple[dict, float]], choice, keys, concept_ids=None) -> dict:
    ids = list(concept_ids) if concept_ids is not None else list(choice)
    ids = ids + [c for c in sorted(choice) if c not in ids]
    out = {}
    for k in keys:
        row = {}
        for cid in ids:
            src = choice.get(cid, "names")
            sc, th = sources[src]
            v = (sc.get(k) or {}).get(cid, 0.0)
            row[cid] = 1.0 if v >= th else 0.0
        out[k] = row
    return out


def run_a4(dirpath: Path, nodes_path: Path, workers: int) -> dict:
    tax, corpus, labels = cb.load(dirpath)
    features = json.loads((dirpath / ab.FEATURES_NAME).read_text(encoding="utf-8"))
    names_map = ab.names_score_map(json.loads((dirpath / ab.NAMES_SCORES_NAME).read_text(encoding="utf-8")))
    nodes_blob = json.loads(nodes_path.read_text(encoding="utf-8"))
    prior = json.loads((dirpath / ab.RUN_NAME).read_text(encoding="utf-8"))
    nidx = cb.name_index(tax)

    inner, val, val_ids = ab.official_train_items(features, corpus)
    rare, common, _ = ab.rare_common(inner)
    val_gold = ab.gold_of(val)
    inner_gold = ab.gold_of(inner)

    # code file lists per repo, the same ones the labels were drawn from
    code = {rid: sorted(set(rep["files"]) | set()) for rid, rep in nodes_blob["repos"].items()}
    rns = {rid: RepoNodes(rid, rep) for rid, rep in nodes_blob["repos"].items()}
    # module members need every code file, not only files with nodes
    all_code: dict[str, list[str]] = {}
    for rid in rns:
        all_code[rid] = sorted(set(code[rid]))

    def idxs_for(it):
        return item_node_idxs(rns[it["repo"]], it["kind"], it["path"], all_code[it["repo"]])

    # node training set from inner items only
    t0 = time.perf_counter()
    train_nodes = []
    for it in inner:
        rn = rns[it["repo"]]
        idxs = sorted(idxs_for(it), key=lambda i: cap_order(it["repo"], *rn.ids[i]))[:NODE_CAP]
        for i in idxs:
            train_nodes.append({"tokens": rn.node_of[rn.ids[i]]["tokens"], "concepts": it["concepts"]})
    node_model = fit_node_model(train_nodes, l2=1.0, workers=workers)
    train_s = time.perf_counter() - t0

    # file model: the kept A0 config, refit on inner exactly as the harness does
    file_model = ab.fit_arm(inner, l2=1.0, weight_mode=ab.WEIGHT_BALANCED, threshold_items=inner)

    def item_scores(items, spread: bool, own_cache: dict) -> dict:
        out = {}
        for it in items:
            rid = it["repo"]
            if rid not in own_cache:
                own = rns[rid].own_scores(node_model, nidx)
                own_cache[rid] = (own, rns[rid].spread(own))
            own, spr = own_cache[rid]
            out[ab.key_of(it)] = rollup(spr if spread else own, idxs_for(it))
        return out

    cache: dict = {}
    node_inner = item_scores(inner, False, cache)
    node_inner_p = item_scores(inner, True, cache)
    node_val = item_scores(val, False, cache)
    node_val_p = item_scores(val, True, cache)
    th_nodes = pick_threshold(inner_gold, node_inner, node_model["concepts"])
    th_nodes_p = pick_threshold(inner_gold, node_inner_p, node_model["concepts"])

    file_val = ab.predict_items(file_model, val)
    # A3 (the current best) recomputed here, checked against the committed run
    a3_choice = ab.hybrid_choice(val_gold, file_val, file_model["threshold"], names_map, ab.NAMES_THRESHOLD, file_model["concepts"])
    a3_scores = ab.apply_hybrid(file_val, file_model["threshold"], names_map, ab.NAMES_THRESHOLD, a3_choice, val_gold.keys())
    m3 = ab.val_metrics(val_gold, a3_scores, 0.5, list(a3_choice), rare, common)
    prior_a3 = next(a for a in prior["arms"] if a["arm"] == "A3")["val"]

    # nodes alone (diagnostic: the node source on its own threshold)
    m_nodes_alone = ab.val_metrics(val_gold, node_val, th_nodes, node_model["concepts"], rare, common)
    m_nodes_alone_p = ab.val_metrics(val_gold, node_val_p, th_nodes_p, node_model["concepts"], rare, common)

    arms = []
    best_name, best_m = "A3", m3
    results = {}
    for name, nv, thn in (("A4", node_val, th_nodes), ("A4p", node_val_p, th_nodes_p)):
        sources = {"names": (names_map, ab.NAMES_THRESHOLD),
                   "model": (file_val, file_model["threshold"]),
                   "nodes": (nv, thn)}
        cids = sorted(set(file_model["concepts"]) | set(node_model["concepts"]))
        choice = three_way_choice(val_gold, sources, cids)
        sc = apply_three(sources, choice, val_gold.keys())
        m = ab.val_metrics(val_gold, sc, 0.5, list(choice), rare, common)
        kept = ab.beats(m, best_m)
        n_by = Counter(choice.values())
        arms.append({"arm": name, "stacked_on": best_name, "kept": kept,
                     "nodes_threshold": thn,
                     "n_choice": dict(sorted(n_by.items())),
                     "nodes_chosen_for": sorted(c for c, v in choice.items() if v == "nodes"),
                     "val": {k: m[k] for k in ("micro_f1", "macro_f1", "rare_micro_f1", "common_micro_f1", "rare_macro_f1", "common_macro_f1")},
                     "val_micro": m["micro"]})
        results[name] = (choice, sources, thn)
        if kept:
            best_name, best_m = name, m

    # timing: node predict + spread + roll-up, per labelled item, on the official train items
    official = inner + val
    t1 = time.perf_counter()
    reps = 3
    for _ in range(reps):
        item_scores(official, True, {})
    el = time.perf_counter() - t1
    n_nodes_timed = sum(len(rns[r].ids) for r in {it["repo"] for it in official}) * reps
    node_model_bytes = len(ab._dump(node_model).encode("ascii"))

    out = {
        "version": "1.0.0", "seed": SEED, "card": 1443,
        "constants": {"node_cap": NODE_CAP, "top_k": TOP_K, "alpha": ALPHA, "max_resolve": MAX_RESOLVE,
                      "names_node_hit": NAMES_NODE_HIT, "node_l2": 1.0},
        "val_repos": val_ids,
        "n_train_nodes": len(train_nodes),
        "nodes_in_corpus": {rid: len(rn.ids) for rid, rn in sorted(rns.items())},
        "edges_in_corpus": {rid: sum(len(v) for v in rn.nb.values()) // 2 for rid, rn in sorted(rns.items())},
        "node_train_s": round(train_s, 3),
        "node_model_bytes": node_model_bytes,
        "file_model_bytes_a3": next(a for a in prior["arms"] if a["arm"] == "A3")["model_bytes"],
        "predict": {"repeats": reps, "n_items": len(official), "elapsed_s": round(el, 3),
                    "ms_per_item": round(el / (len(official) * reps) * 1000, 3),
                    "ms_per_node": round(el / max(1, n_nodes_timed) * 1000, 4),
                    "note": "node model predict for every node of the item repos, spread and roll-up; node extraction not included"},
        "a3_recomputed_val": {k: m3[k] for k in ("micro_f1", "macro_f1", "rare_micro_f1", "common_micro_f1")},
        "a3_committed_val": {k: prior_a3[k] for k in ("micro_f1", "macro_f1", "rare_micro_f1", "common_micro_f1")},
        "nodes_alone_val": {"A4": {k: m_nodes_alone[k] for k in ("micro_f1", "macro_f1")},
                            "A4p": {k: m_nodes_alone_p[k] for k in ("micro_f1", "macro_f1")}},
        "arms": arms,
        "best_arm": best_name,
    }

    # held-out only for a kept A4 arm
    if best_name in results:
        choice, _, thn = results[best_name]
        spread = best_name == "A4p"
        official_items = inner + val
        t0 = time.perf_counter()
        f_model = ab.fit_arm(official_items, l2=1.0, weight_mode=ab.WEIGHT_BALANCED, threshold_items=official_items)
        tn = []
        for it in official_items:
            rn = rns[it["repo"]]
            idxs = sorted(idxs_for(it), key=lambda i: cap_order(it["repo"], *rn.ids[i]))[:NODE_CAP]
            for i in idxs:
                tn.append({"tokens": rn.node_of[rn.ids[i]]["tokens"], "concepts": it["concepts"]})
        nonlocal_model = fit_node_model(tn, l2=1.0, workers=workers)
        node_model.clear(); node_model.update(nonlocal_model)
        c2: dict = {}
        off_gold = ab.gold_of(official_items)
        th_n_final = pick_threshold(off_gold, item_scores(official_items, spread, c2), node_model["concepts"])
        sets = ct._set_ids(corpus)
        trained = [c["id"] for c in tax["concepts"] if c.get("status") == "trained"]
        held = {}
        baseline = json.loads((dirpath / "baseline-run.json").read_text(encoding="utf-8"))
        for split in ("heldout_structured", "heldout_flat"):
            items = [it for it in features["items"] if it["repo"] in sets[split]]
            gold = ab.gold_of(items)
            sources = {"names": (names_map, ab.NAMES_THRESHOLD),
                       "model": (ab.predict_items(f_model, items), f_model["threshold"]),
                       "nodes": (item_scores(items, spread, c2), th_n_final)}
            sc = apply_three(sources, choice, gold.keys(), concept_ids=trained)
            ev = ab.evaluate_split(gold, sc, 0.5, trained)
            base = baseline["configs"]["names"][split]
            held[split] = {"items": ev["items"], "micro": ev["micro"], "macro": ev["macro"],
                           "names_micro_f1": base["micro"]["f1"], "names_macro_f1": base["macro"]["f1"],
                           "a3_micro_f1": prior["final"]["heldout"][split]["micro"]["f1"] if "heldout" in prior.get("final", {}) else None}
        out["final"] = {"arm": best_name, "nodes_threshold": th_n_final, "refit_s": round(time.perf_counter() - t0, 3), "heldout": held}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["extract-nodes", "run"])
    ap.add_argument("--dir", type=Path, default=cb.DEFAULT_DIR)
    ap.add_argument("--clones", type=Path)
    ap.add_argument("--nodes", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    if a.cmd == "extract-nodes":
        if a.clones is None:
            ap.error("extract-nodes needs --clones")
        t0 = time.perf_counter()
        blob = extract_nodes(a.dir, a.clones)
        blob["extract_s"] = round(time.perf_counter() - t0, 3)
        text = json.dumps(blob, sort_keys=True, separators=(",", ":")) + "\n"
    else:
        if a.nodes is None:
            ap.error("run needs --nodes")
        text = ab._dump(run_a4(a.dir, a.nodes, a.workers))
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
