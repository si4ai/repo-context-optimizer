"""
Standard-library scorer for the rco_concepts cycle 10 CPU shadow model (v0002).

The bundle is pure JSON under src/rco/models/rco_concepts/v0002/ and contains
both parts of the blend: 0.75 * the cycle 9 hash-projection head and 0.25 * the
structured item-vs-label pair head. Recall profile: band 0.30 to 0.35, gray
labels accepted. No judge and no network.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Mapping, Sequence

from rco.core import textio
from rco.models import rco_concepts as M

MODEL_VERSION = "v0002"
HEAD_TYPE = "cycle10_cpu_blend"
_REQUIRED = ("manifest.json", "head.json", "profiles.json")
TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+")
SIG_KEYS = (
    "class_count", "command_count", "edge_count", "external_count", "file_count",
    "func_count", "line_count", "method_count", "route_count", "shape_token_count",
    "symbol_count", "table_count", "test_file_count",
)
FEATURES = (
    "tok_jaccard", "tok_overlap_label", "ident_jaccard", "path_jaccard",
    "ext_jaccard", "raw_name_hit", "char3_jaccard", "bm25",
    "tfidf_cos", "char_tfidf_cos", "len_ratio_chars",
    "shared_dir_depth", "mean_path_depth", "kind_module",
) + tuple(f"sig_{k}" for k in SIG_KEYS)


def _split_ident(tok: str) -> list[str]:
    parts: list[str] = []
    for chunk in re.split(r"[_\-]+", tok):
        if chunk:
            found = CAMEL_RE.findall(chunk)
            parts.extend(found if found else [chunk])
    return [p.lower() for p in parts if p]


def _csv(v: str) -> list[str]:
    return [x.strip() for x in v.split(",") if x.strip()]


def _char3(s: str) -> set[str]:
    s = re.sub(r"\s+", " ", s.lower())
    return {s[i:i + 3] for i in range(len(s) - 2)}


def _jacc(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _tfidf(text: str, idf: Mapping[str, float], chars: bool) -> dict[str, float]:
    text = text.lower()
    counts: Counter[str] = Counter()
    if chars:
        for word in text.split():
            w = " " + word + " "
            for n in range(3, 6):
                offset = 0
                gram = w[offset:offset + n]
                if gram in idf:
                    counts[gram] += 1
                while offset + n < len(w):
                    offset += 1
                    gram = w[offset:offset + n]
                    if gram in idf:
                        counts[gram] += 1
                if offset == 0:
                    break
    else:
        counts.update(t for t in TOKEN_RE.findall(text) if t in idf)
    vec = {t: (1.0 + math.log(n)) * idf[t] for t, n in counts.items()}
    norm = math.sqrt(sum(x * x for x in vec.values()))
    if norm > 0.0:
        vec = {t: x / norm for t, x in vec.items()}
    return vec


def _finite(value: Any) -> float:
    x = float(value)
    if not math.isfinite(x):
        raise ValueError("non-finite model value")
    return x


@dataclass
class Cycle10Model:
    data: dict
    version: str
    cycle_id: str
    labels: tuple[str, ...]
    band: tuple[float, float, str]
    label_cache: list[dict] = field(default_factory=list)
    inverted: list[dict[str, list[tuple[int, float]]]] = field(default_factory=list)
    idf: dict[str, float] = field(default_factory=dict)

    def prepare(self) -> None:
        d = self.data
        self.label_cache = []
        self.inverted = [defaultdict(list), defaultdict(list)]
        for j, lv in enumerate(d["label_views"]):
            self.label_cache.append({
                "toks": set(lv["toks"]),
                "raw": set(lv["raw"]),
                "chars": _char3(lv["text"][:2000]),
                "len": math.log1p(max(len(lv["text"]), 1)),
            })
            for k, kind in enumerate(("word", "char")):
                for term, value in _tfidf(lv["text"], d["tfidf"][kind], chars=k == 1).items():
                    self.inverted[k][term].append((j, value))
        n = d["bm25"]["N"]
        self.idf = {}
        terms = set().union(*(lv["toks"] for lv in self.label_cache))
        for term in terms:
            df = d["bm25"]["df"].get(term, 0)
            self.idf[term] = math.log(1.0 + (n - df + 0.5) / (df + 0.5))


def read_bundle(directory: Path | str | None = None) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    if directory:
        root = Path(directory)
        if not root.is_dir():
            raise M.ModelError("rco_concepts shadow model directory is absent")
        for name in _REQUIRED:
            p = root / name
            if not p.is_file():
                raise M.ModelError(f"rco_concepts shadow model is missing {name}")
            try:
                out[name] = textio.read_outside(p)
            except OSError as e:
                raise M.ModelError(f"rco_concepts shadow model file {name} is unreadable: {type(e).__name__}") from e
    else:
        base = resources.files("rco.models.rco_concepts").joinpath(MODEL_VERSION)
        for name in _REQUIRED:
            try:
                out[name] = base.joinpath(name).read_bytes()
            except OSError as e:
                raise M.ModelError(f"bundled rco_concepts shadow model is missing {name}") from e
    return out


def override_directory() -> str | None:
    return os.environ.get(M.ENV_MODEL) or None


def load_map_model() -> Cycle10Model | M.ConceptsModel:
    """Load the cycle 10 map model, or the RCO_CONCEPTS_SHADOW_MODEL override.

    An override may be a cycle 10 bundle or a legacy linear_logistic bundle
    (such as v0001), which lets callers keep the previous model in shadow mode.
    """
    directory = override_directory()
    if directory:
        root = Path(directory)
        manifest_path = root / "manifest.json"
        if root.is_dir() and manifest_path.is_file():
            try:
                manifest = M._parse(textio.read_outside(manifest_path), "manifest.json")
            except OSError as e:
                raise M.ModelError(f"rco_concepts shadow model file manifest.json is unreadable: {type(e).__name__}") from e
            if manifest.get("head_type") != HEAD_TYPE:
                return M.load_model(directory)
    return load_model(directory)


def load_model(directory: Path | str | None = None) -> Cycle10Model:
    raw = read_bundle(directory)
    manifest = M._parse(raw["manifest.json"], "manifest.json")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise M.ModelError("manifest.json has no files table")
    for name in ("head.json", "profiles.json"):
        if name not in files:
            raise M.ModelError(f"manifest.json has no checksum for {name}")
    for name, want in files.items():
        if name not in raw:
            raise M.ModelError(f"rco_concepts shadow model is missing {name}")
        if hashlib.sha256(raw[name]).hexdigest() != want:
            raise M.ModelError(f"rco_concepts shadow model file {name} does not match manifest.json")
    d = M._parse(raw["head.json"], "head.json")
    profiles = M._parse(raw["profiles.json"], "profiles.json")
    try:
        if d.get("type") != HEAD_TYPE or manifest.get("head_type") != HEAD_TYPE:
            raise ValueError("not a cycle 10 CPU blend")
        if d.get("allow_judge") is not False or d.get("shadow_only") is not True:
            raise ValueError("model must be shadow-only without a judge")
        labels = tuple(str(x) for x in d["labels"])
        if not labels or len(set(labels)) != len(labels):
            raise ValueError("invalid labels")
        if tuple(d["feature_names"]) != FEATURES:
            raise ValueError("unexpected features")
        c9 = d["cycle9"]
        dims = int(c9["dims"])
        if dims <= 0:
            raise ValueError("invalid dimensions")
        for lb in labels:
            weights = c9["weights"][lb]
            if len(weights) != dims:
                raise ValueError("misshaped weights")
            for w in weights:
                _finite(w)
            c9["biases"][lb] = _finite(c9["biases"][lb])
        if len(d["models"]) != len(labels) or len(d["label_views"]) != len(labels):
            raise ValueError("label counts differ")
        for pair, lv in zip(d["models"], d["label_views"]):
            if pair["kind"] == "const":
                _finite(pair["value"])
            elif pair["kind"] == "lr":
                if len(pair["coef"]) != len(FEATURES):
                    raise ValueError("misshaped pair coefficients")
                for w in pair["coef"]:
                    _finite(w)
                _finite(pair["intercept"])
            else:
                raise ValueError("unknown pair model")
            if not isinstance(lv["text"], str):
                raise ValueError("invalid label text")
            for key in ("toks", "raw"):
                if not isinstance(lv[key], list) or not all(isinstance(x, str) for x in lv[key]):
                    raise ValueError("invalid label tokens")
        for key in ("w_cycle9", "w_pair"):
            d["blend"][key] = _finite(d["blend"][key])
        bm = d["bm25"]
        if int(bm["N"]) <= 0 or _finite(bm["avgdl"]) <= 0:
            raise ValueError("invalid bm25 statistics")
        bm["df"] = {str(k): _finite(v) for k, v in bm["df"].items()}
        for kind in ("word", "char"):
            idf = d["tfidf"][kind]
            if not isinstance(idf, dict):
                raise ValueError("invalid tfidf")
            for value in idf.values():
                _finite(value)
        prof = profiles["recall"]
        band = prof["default_band"]
        low, high = _finite(band["low"]), _finite(band["high"])
        if not 0.0 <= low <= high <= 1.0:
            raise ValueError("invalid recall band")
        model = Cycle10Model(d, str(manifest.get("version", "")), str(manifest.get("cycle_id", "")),
                             labels, (low, high, str(prof.get("gray_fallback", "undecided"))))
        model.prepare()
    except M.ModelError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as e:
        raise M.ModelError(f"rco_concepts shadow model has an unexpected shape: {type(e).__name__}") from e
    return model


def _cycle9(model: Cycle10Model, text: str) -> list[float]:
    c9 = model.data["cycle9"]
    dims = int(c9["dims"])
    vec: dict[int, float] = defaultdict(float)

    def add(feature: str) -> None:
        digest = hashlib.blake2b(textio.key_bytes(feature), digest_size=8).digest()
        raw = int.from_bytes(digest, "little")
        vec[raw % dims] += 1.0 if ((raw >> 63) & 1) == 0 else -1.0

    for tok in TOKEN_RE.findall(text.lower()):
        add(f"w:{tok}")
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                add(f"c:{tok[i:i + 3]}")
    norm = math.sqrt(sum(v * v for v in vec.values()))
    sparse = [(i, v / norm) for i, v in vec.items() if v] if norm > 0.0 else []
    out = []
    for lb in model.labels:
        w = c9["weights"][lb]
        out.append(M._sigmoid(c9["biases"][lb] + sum(w[i] * x for i, x in sparse)))
    return out


def score_one(model: Cycle10Model, text: str, metadata: Mapping[str, Any] | None = None) -> M.ConceptsScore:
    d = model.data
    metadata = metadata or {}
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            fields[k.strip()] = v
    path_toks: list[str] = []
    depths: list[int] = []
    shared = 0
    prefix: list[str] | None = None
    for p in _csv(fields.get("paths", "")) + _csv(fields.get("edges", "")):
        comps = [c for c in p.split("/") if c]
        depths.append(len(comps))
        for c in comps:
            path_toks.extend(_split_ident(c.rsplit(".", 1)[0]))
        if prefix is None:
            prefix = comps
        else:
            n = 0
            while n < len(prefix) and n < len(comps) and prefix[n] == comps[n]:
                n += 1
            prefix = prefix[:n]
    shared = len(prefix or [])
    mean_depth = sum(depths) / len(depths) if depths else 0.0
    raw_idents: set[str] = set()
    ident_toks: list[str] = []
    for s in _csv(fields.get("symbols", "")):
        raw_idents.add(s.lower())
        ident_toks.extend(_split_ident(s))
    raw_ext: set[str] = set()
    ext_toks: list[str] = []
    for s in _csv(fields.get("externals", "")):
        raw_ext.add(s.lower())
        ext_toks.extend(_split_ident(s))
    shape_toks: list[str] = []
    for s in _csv(fields.get("shape", "")):
        shape_toks.extend(_split_ident(s.replace(":", "_")))
    all_toks = path_toks + ident_toks + ext_toks + shape_toks
    tok_set, path_set = set(all_toks), set(path_toks)
    ident_set, ext_set = set(ident_toks), set(ext_toks)
    item_chars = _char3(text[:4000])
    sig = metadata.get("signals", {}) or {}
    sigvals = [math.log1p(float(sig.get(k, 0.0) or 0.0)) for k in SIG_KEYS]
    kind_module = 1.0 if metadata.get("kind") == "module" else 0.0

    cosines: list[list[float]] = []
    for k, kind in enumerate(("word", "char")):
        cos = [0.0] * len(model.labels)
        inv = model.inverted[k]
        for term, value in _tfidf(text, d["tfidf"][kind], chars=k == 1).items():
            for j, other in inv.get(term, ()):
                cos[j] += value * other
        cosines.append(cos)

    tf = Counter(all_toks)
    dl = len(all_toks) or 1
    k1, b = 1.2, 0.75
    norm_bm = k1 * (1.0 - b + b * dl / d["bm25"]["avgdl"])
    bm_terms = {t: model.idf[t] * (freq * (k1 + 1.0)) / (freq + norm_bm)
                for t, freq in tf.items() if t in model.idf}

    base = _cycle9(model, text)
    w9, wp = d["blend"]["w_cycle9"], d["blend"]["w_pair"]
    length = math.log1p(len(text))
    raw_item = raw_idents | raw_ext
    scores: dict[str, float] = {}
    accepted: list[str] = []
    gray: list[str] = []
    for j, lb in enumerate(model.labels):
        lv = model.label_cache[j]
        lt = lv["toks"]
        lc = lv["chars"]
        pair = d["models"][j]
        if pair["kind"] == "const":
            pp = 0.98 if pair["value"] > 0.5 else 0.02
        else:
            f = [
                _jacc(tok_set, lt),
                len(tok_set & lt) / len(lt) if lt else 0.0,
                _jacc(ident_set, lt),
                _jacc(path_set, lt),
                _jacc(ext_set, lt),
                len(raw_item & lv["raw"]) / len(lv["raw"]) if lv["raw"] else 0.0,
                len(item_chars & lc) / len(item_chars | lc) if item_chars and lc else 0.0,
                sum(bm_terms[t] for t in lt if t in bm_terms),
                cosines[0][j],
                cosines[1][j],
                length / lv["len"],
                float(shared),
                float(mean_depth),
                kind_module,
                *sigvals,
            ]
            pp = M._sigmoid(pair["intercept"] + sum(a * x for a, x in zip(pair["coef"], f)))
        score = w9 * base[j] + wp * pp
        if not math.isfinite(score):
            raise M.ModelError("rco_concepts shadow model produced a non-finite score")
        scores[lb] = score
        local, yes = M.band_decision(score, *model.band)
        if local == "gray":
            gray.append(lb)
        if yes:
            accepted.append(lb)
    return M.ConceptsScore(tuple(sorted(accepted)), tuple(sorted(gray)), scores, "recall")


def score_map(model: Cycle10Model, texts: Sequence[str],
              metadata: Sequence[Mapping[str, Any] | None]) -> list[M.ConceptsScore]:
    if len(texts) != len(metadata):
        raise ValueError("each text needs one metadata entry")
    return [score_one(model, t, m) for t, m in zip(texts, metadata)]
