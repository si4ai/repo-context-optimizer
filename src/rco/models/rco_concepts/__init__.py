"""Pure-JSON scorer for the rco_concepts shadow candidate (stage 1: shadow).

The candidate is the champion ucb-t000-5389f1 (hash_projection 512 dims,
linear_logistic head, temperature calibration 0.7) plus the deterministic
cs.ml taxonomy-prior overlay (boxwatch_taxonomy_prior_1). Its head is about
530 KB of JSON, over the 100 KB budget for a bundled model, so it is not
checked in and not shipped in the wheel. It is loaded from a directory the
caller names (ConceptScorer shadow_model, or RCO_CONCEPTS_SHADOW_MODEL):

  manifest.json     labels, encoder dims, sha256 of the other files
  head.json         per-label weights and biases
  calibrator.json   {"method": "temperature", "temperature": 0.7}
  profiles.json     recall / balanced / precision bands
  overlay_spec.json the cs.ml vocabulary (optional; the packaged copy is used otherwise)

Scoring repeats what hc does for a text item, in the standard library only:

1. hash-project the RcoSignalAdapter text (word tokens and char 3-grams,
   blake2b, 512 dims, L2 norm);
2. linear logistic head per label, then temperature scaling;
3. the recall band: score > high accepts, score < low rejects, else gray, and
   a gray label takes the recall fallback (accept). With the candidate band
   0.55 to 0.75 this is "score >= 0.55";
4. the overlay adds cs.ml when the lowercased [a-z0-9_]+ tokens of the adapter
   text meet the taxonomy cs.ml names and imports.

Precision vs recall: rco is an agent discovery and context tool, so a missed
concept (false negative) hides files an agent needs, while an extra candidate
(false positive) is cheap to skim. The shadow candidate therefore decides with
its recall profile, which accepts gray labels. Held-out (225 rows): champion
recall micro F1 0.3828 (precision 0.6049, recall 0.28); with the overlay
0.4234 (precision 0.5691, recall 0.3371). The overlay trades precision for
recall on cs.ml, which has no training positives.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from rco.core import textio

DEFAULT_PROFILE = "recall"
OVERLAY_FILE = "overlay_spec.json"
_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")
_REQUIRED = ("manifest.json", "head.json", "calibrator.json", "profiles.json")


class ModelError(RuntimeError):
    """the rco_concepts shadow model directory is missing, unreadable or malformed."""


@dataclass(frozen=True)
class ConceptsModel:
    dims: int
    labels: tuple[str, ...]
    weights: dict[str, tuple[float, ...]]
    biases: dict[str, float]
    temperature: float
    bands: dict[str, tuple[float, float, str]]  # profile -> (low, high, gray_fallback)
    overlay_label: str
    overlay_vocab: frozenset[str]
    champion: str


@dataclass(frozen=True)
class ConceptsScore:
    accepted: tuple[str, ...]
    gray: tuple[str, ...]
    overlay_added: bool
    scores: dict[str, float]
    profile: str


def packaged_overlay() -> dict:
    """the packaged cs.ml taxonomy-prior overlay spec."""
    raw = resources.files("rco.models.rco_concepts").joinpath(OVERLAY_FILE).read_bytes()
    return json.loads(textio.decode_outside(raw))


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(textio.decode_outside(textio.read_outside(path)))
    except (OSError, ValueError) as e:
        raise ModelError(f"rco_concepts shadow model file {path.name} is unreadable: {type(e).__name__}") from e
    if not isinstance(data, dict):
        raise ModelError(f"rco_concepts shadow model file {path.name} is not a JSON object")
    return data


def load_model(directory: Path | str | None) -> ConceptsModel:
    """Load and check the external rco_concepts shadow model directory."""
    if directory is None or str(directory) == "":
        raise ModelError("no rco_concepts shadow model directory configured "
                         "(set shadow_model or RCO_CONCEPTS_SHADOW_MODEL)")
    root = Path(directory)
    if not root.is_dir():
        raise ModelError("rco_concepts shadow model directory is absent")
    for name in _REQUIRED:
        if not (root / name).is_file():
            raise ModelError(f"rco_concepts shadow model is missing {name}")
    manifest = _read_json(root / "manifest.json")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ModelError("manifest.json has no files table")
    for name, want in files.items():
        if not isinstance(name, str) or Path(name).name != name or name in (".", ".."):
            raise ModelError("manifest.json files must be plain names inside the model directory")
        p = root / name
        if not p.is_file():
            raise ModelError(f"rco_concepts shadow model is missing {name}")
        if hashlib.sha256(textio.read_outside(p)).hexdigest() != want:
            raise ModelError(f"rco_concepts shadow model file {name} does not match manifest.json")
    head = _read_json(root / "head.json")
    cal = _read_json(root / "calibrator.json")
    profiles = _read_json(root / "profiles.json")
    overlay = _read_json(root / OVERLAY_FILE) if (root / OVERLAY_FILE).is_file() else packaged_overlay()
    try:
        dims = int(head["dims"])
        labels = tuple(str(x) for x in head["labels"])
        weights = {str(k): tuple(float(v) for v in vals) for k, vals in head["weights"].items()}
        biases = {str(k): float(v) for k, v in head["biases"].items()}
        if head.get("type", "linear_logistic") != "linear_logistic":
            raise ModelError("rco_concepts shadow head must be linear_logistic")
        if dims <= 0 or not labels:
            raise ModelError("rco_concepts shadow head has no dims or labels")
        for label in labels:
            if label not in weights or label not in biases or len(weights[label]) != dims:
                raise ModelError(f"rco_concepts shadow head is missing or misshaped for label {label!r}")
        if cal.get("method") != "temperature":
            raise ModelError("rco_concepts shadow calibrator must be temperature")
        temperature = float(cal["temperature"])
        if not temperature > 0.0:
            raise ModelError("rco_concepts shadow temperature must be positive")
        bands: dict[str, tuple[float, float, str]] = {}
        for name, prof in profiles.items():
            band = prof["default_band"]
            bands[str(name)] = (float(band["low"]), float(band["high"]), str(prof.get("gray_fallback", "undecided")))
        if DEFAULT_PROFILE not in bands:
            raise ModelError("rco_concepts shadow profiles have no recall profile")
        overlay_label = str(overlay["label"])
        vocab = frozenset(str(v).lower() for v in overlay["vocab"])
    except ModelError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise ModelError(f"rco_concepts shadow model has an unexpected shape: {type(e).__name__}") from e
    return ConceptsModel(dims, labels, weights, biases, temperature, bands, overlay_label, vocab,
                         str(manifest.get("champion", "")))


def hash_project(text: str, dims: int) -> list[float]:
    vec = [0.0] * dims
    feats: list[str] = []
    for tok in _TOKEN_RE.findall(text.lower()):
        feats.append(f"w:{tok}")
        if len(tok) >= 3:
            feats.extend(f"c:{tok[i:i + 3]}" for i in range(len(tok) - 2))
    for feat in feats:
        raw = int.from_bytes(hashlib.blake2b(textio.key_bytes(feat), digest_size=8).digest(), "little")
        vec[raw % dims] += 1.0 if ((raw >> 63) & 1) == 0 else -1.0
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm > 0.0 else vec


def _sigmoid(z: float) -> float:
    if z >= 0.0:
        return 1.0 / (1.0 + math.exp(-min(z, 60.0)))
    ez = math.exp(max(z, -60.0))
    return ez / (1.0 + ez)


def temperature_scale(p: float, temperature: float) -> float:
    cp = min(max(p, 1e-6), 1.0 - 1e-6)
    return _sigmoid(math.log(cp / (1.0 - cp)) / temperature)


def calibrated_scores(model: ConceptsModel, text: str) -> dict[str, float]:
    x = hash_project(text, model.dims)
    out: dict[str, float] = {}
    for label in model.labels:
        z = model.biases[label] + sum(w * xi for w, xi in zip(model.weights[label], x))
        out[label] = temperature_scale(_sigmoid(z), model.temperature)
    return out


def band_decision(score: float, low: float, high: float, fallback: str) -> tuple[str, bool]:
    """(local band state, decided accept?) for one label score."""
    if score > high:
        local = "accept"
    elif score < low:
        local = "reject"
    else:
        local = "gray"
    if local != "gray":
        return local, local == "accept"
    return local, fallback == "accept"


def overlay_fires(model: ConceptsModel, text: str) -> bool:
    return bool({t.lower() for t in _TOKEN_RE.findall(text)} & model.overlay_vocab)


def score_text(model: ConceptsModel, text: str, profile: str = DEFAULT_PROFILE) -> ConceptsScore:
    if profile not in model.bands:
        raise ModelError(f"rco_concepts shadow model has no profile {profile!r}")
    low, high, fallback = model.bands[profile]
    scores = calibrated_scores(model, text)
    accepted: list[str] = []
    gray: list[str] = []
    for label in model.labels:
        local, yes = band_decision(scores[label], low, high, fallback)
        if local == "gray":
            gray.append(label)
        if yes:
            accepted.append(label)
    added = False
    if overlay_fires(model, text) and model.overlay_label not in accepted:
        accepted.append(model.overlay_label)
        added = True
    return ConceptsScore(tuple(sorted(accepted)), tuple(sorted(gray)), added, scores, profile)
