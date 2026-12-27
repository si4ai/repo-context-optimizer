"""
Scorer for the bundled rco_concepts shadow model (stage 1: shadow).

The bundled model is the hc 0.2.1 native rco_concepts v0001 candidate
(BAAI/bge-base-en-v1.5 sentence embeddings, 768 dims, linear_logistic head,
recall band 0.35 to 0.55, gray labels accepted). It is checked in as pure JSON
under src/rco/models/rco_concepts/v0001/ (manifest.json, head.json,
profiles.json) and needs no external overlay_spec.json: the zero-support label
priors of its training recipe are already folded into the stored weights.

The 438 MB encoder weights are not bundled. They are loaded from the local
encoder cache only (local_files_only=True), through the optional
sentence-transformers package. When sentence-transformers is not installed, or
the encoder is not cached, EncoderUnavailable is raised and the shadow caller
skips scoring with one stderr note.

Scoring repeats what hc predict does for a text item:

1. embed the text with bge-base-en-v1.5, L2 normalized;
2. linear logistic head per label, sigmoid, no calibration (the artifact has
   no calibrator);
3. the recall band: score > high accepts, score < low rejects, else gray, and
   a gray label takes the recall fallback (accept). With the band 0.35 to 0.55
   this is "score >= 0.35".

Precision vs recall: rco is an agent discovery and context tool, so a missed
concept (false negative) hides files an agent needs, while an extra candidate
(false positive) is cheap to skim. The shadow model therefore decides with its
recall profile, which accepts gray labels. Held-out (225 rows, hc predict
--no-judge): recall micro F1 0.4698 (precision 0.5852, recall 0.3924), against
0.4234 for the previous external candidate with its cs.ml overlay.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Callable, Sequence

from rco.core import textio

DEFAULT_PROFILE = "recall"
MODEL_VERSION = "v0001"
ENCODER_NAME = "BAAI/bge-base-en-v1.5"
ENCODER_REVISION = "main"
ENV_MODEL = "RCO_CONCEPTS_SHADOW_MODEL"
_REQUIRED = ("manifest.json", "head.json", "profiles.json")

EmbedFn = Callable[[Sequence[str]], list[list[float]]]


class ModelError(RuntimeError):
    """the rco_concepts shadow model is missing, unreadable or malformed."""


class EncoderUnavailable(RuntimeError):
    """sentence-transformers is not installed, or the bge-base encoder is not cached locally."""


@dataclass(frozen=True)
class ConceptsModel:
    dims: int
    labels: tuple[str, ...]
    weights: dict[str, tuple[float, ...]]
    biases: dict[str, float]
    bands: dict[str, tuple[float, float, str]]  # profile -> (low, high, gray_fallback)
    version: str
    encoder: str


@dataclass(frozen=True)
class ConceptsScore:
    accepted: tuple[str, ...]
    gray: tuple[str, ...]
    scores: dict[str, float]
    profile: str


def _parse(raw: bytes, name: str) -> dict:
    try:
        data = json.loads(textio.decode_outside(raw))
    except ValueError as e:
        raise ModelError(f"rco_concepts shadow model file {name} is unreadable: {type(e).__name__}") from e
    if not isinstance(data, dict):
        raise ModelError(f"rco_concepts shadow model file {name} is not a JSON object")
    return data


def _read_dir(root: Path) -> dict[str, bytes]:
    if not root.is_dir():
        raise ModelError("rco_concepts shadow model directory is absent")
    out: dict[str, bytes] = {}
    for name in _REQUIRED:
        p = root / name
        if not p.is_file():
            raise ModelError(f"rco_concepts shadow model is missing {name}")
        try:
            out[name] = textio.read_outside(p)
        except OSError as e:
            raise ModelError(f"rco_concepts shadow model file {name} is unreadable: {type(e).__name__}") from e
    return out


def _read_bundled() -> dict[str, bytes]:
    base = resources.files("rco.models.rco_concepts").joinpath(MODEL_VERSION)
    out: dict[str, bytes] = {}
    for name in _REQUIRED:
        try:
            out[name] = base.joinpath(name).read_bytes()
        except OSError as e:
            raise ModelError(f"bundled rco_concepts shadow model is missing {name}") from e
    return out


def load_model(directory: Path | str | None = None) -> ConceptsModel:
    """Load and check the bundled rco_concepts v0001 model, or a directory that overrides it.

    directory, when given (or RCO_CONCEPTS_SHADOW_MODEL), names another copy of the
    same hc-native layout. With neither, the bundled model is used.
    """
    if directory is None or str(directory) == "":
        directory = os.environ.get(ENV_MODEL) or None
    raw = _read_dir(Path(directory)) if directory else _read_bundled()
    manifest = _parse(raw["manifest.json"], "manifest.json")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ModelError("manifest.json has no files table")
    for name, want in files.items():
        if name not in raw:
            raise ModelError(f"rco_concepts shadow model is missing {name}")
        if hashlib.sha256(raw[name]).hexdigest() != want:
            raise ModelError(f"rco_concepts shadow model file {name} does not match manifest.json")
    head = _parse(raw["head.json"], "head.json")
    profiles = _parse(raw["profiles.json"], "profiles.json")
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
        bands: dict[str, tuple[float, float, str]] = {}
        for name, prof in profiles.items():
            band = prof["default_band"]
            bands[str(name)] = (float(band["low"]), float(band["high"]), str(prof.get("gray_fallback", "undecided")))
        if DEFAULT_PROFILE not in bands:
            raise ModelError("rco_concepts shadow profiles have no recall profile")
    except ModelError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise ModelError(f"rco_concepts shadow model has an unexpected shape: {type(e).__name__}") from e
    recipe = manifest.get("recipe") if isinstance(manifest.get("recipe"), dict) else {}
    return ConceptsModel(dims, labels, weights, biases, bands, str(manifest.get("version", "")),
                         str(recipe.get("encoder", ENCODER_NAME)))


_ENCODER: dict[str, object] = {}


def quiet_progress_bars() -> None:
    """Keep the encoder load from drawing a "Loading weights" progress bar on stderr.

    transformers draws that bar through tqdm while it loads the weights, even
    with local_files_only. Shadow scoring is a side log, so its stderr stays
    the one note rco prints itself. The switch is process-wide and stays off:
    rco draws no progress bars of its own.
    """
    os.environ.setdefault("TQDM_DISABLE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    try:
        from transformers.utils import logging as hf_logging  # type: ignore[import-not-found]
    except Exception:  # transformers absent or broken: the env flags still apply
        return
    try:
        hf_logging.disable_progress_bar()
    except Exception:
        pass


def sentence_transformer_embedder(model_name: str = ENCODER_NAME) -> EmbedFn:
    """An embedder over the locally cached encoder; raises EncoderUnavailable when it cannot load."""
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
    except ImportError as e:
        raise EncoderUnavailable("sentence-transformers is not installed") from e
    model = _ENCODER.get(model_name)
    if model is None:
        quiet_progress_bars()
        try:
            model = SentenceTransformer(model_name, device="cpu", revision=ENCODER_REVISION,
                                        local_files_only=True)
        except Exception as e:  # not cached, corrupt cache, or backend failure
            raise EncoderUnavailable(f"{model_name} is not available in the local cache "
                                     f"({type(e).__name__})") from e
        _ENCODER[model_name] = model

    def embed(texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        encode = getattr(model, "encode")  # the sentence-transformers embedding call, not a text codec
        raw = encode(list(texts), normalize_embeddings=True, show_progress_bar=False)  # type: ignore[attr-defined]
        return [[float(x) for x in row] for row in raw]

    return embed


def _sigmoid(z: float) -> float:
    if z >= 0.0:
        return 1.0 / (1.0 + math.exp(-min(z, 60.0)))
    ez = math.exp(max(z, -60.0))
    return ez / (1.0 + ez)


def head_scores(model: ConceptsModel, vector: Sequence[float]) -> dict[str, float]:
    if len(vector) != model.dims:
        raise ModelError(f"rco_concepts shadow encoder returned {len(vector)} dims, expected {model.dims}")
    out: dict[str, float] = {}
    for label in model.labels:
        z = model.biases[label] + sum(w * xi for w, xi in zip(model.weights[label], vector))
        out[label] = _sigmoid(z)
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


def decide(model: ConceptsModel, scores: dict[str, float], profile: str = DEFAULT_PROFILE) -> ConceptsScore:
    if profile not in model.bands:
        raise ModelError(f"rco_concepts shadow model has no profile {profile!r}")
    low, high, fallback = model.bands[profile]
    accepted: list[str] = []
    gray: list[str] = []
    for label in model.labels:
        local, yes = band_decision(scores[label], low, high, fallback)
        if local == "gray":
            gray.append(label)
        if yes:
            accepted.append(label)
    return ConceptsScore(tuple(sorted(accepted)), tuple(sorted(gray)), scores, profile)


def score_vectors(model: ConceptsModel, vectors: Sequence[Sequence[float]],
                  profile: str = DEFAULT_PROFILE) -> list[ConceptsScore]:
    return [decide(model, head_scores(model, v), profile) for v in vectors]


def score_texts(model: ConceptsModel, texts: Sequence[str], embedder: EmbedFn | None = None,
                profile: str = DEFAULT_PROFILE) -> list[ConceptsScore]:
    """Score texts in one encoder batch. embedder defaults to the cached bge-base encoder."""
    if not texts:
        return []
    emb = embedder if embedder is not None else sentence_transformer_embedder(model.encoder)
    return score_vectors(model, emb(list(texts)), profile)


def score_text(model: ConceptsModel, text: str, embedder: EmbedFn | None = None,
               profile: str = DEFAULT_PROFILE) -> ConceptsScore:
    return score_texts(model, [text], embedder, profile)[0]
