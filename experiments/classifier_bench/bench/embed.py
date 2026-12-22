"""Embedders with a blob-sha cache: each distinct text is embedded once per model.

bge-small runs through fastembed (ONNX, CPU) with 256-token windows (step 192) mean
pooled for long text, then L2-normalised. Static models (model2vec) embed whole text.
The cache key is sha256(model, text), so a re-run or a second arm never re-embeds.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

import numpy as np

MODELS = {
    "bge-small": ("transformer", "BAAI/bge-small-en-v1.5"),
    "potion32m": ("static", "minishlab/potion-base-32M"),
    "potion8m": ("static", "minishlab/potion-base-8M"),
    "coderank": ("external", "nomic-ai/CodeRankEmbed"),  # embedded on the GPU host, see gpu_embed.py
}
_loaded: dict = {}


def sha(model: str, text: str) -> str:
    return hashlib.sha256((model + "\0" + text).encode("utf-8")).hexdigest()


def _load(model: str, cache_dir: Path, threads: int):
    key = (model, threads)
    if key not in _loaded:
        kind, mid = MODELS[model]
        if kind == "external":
            raise RuntimeError(f"{model} embeddings come from the GPU host (gpu_embed.py); a cache miss means texts.jsonl is stale")
        if kind == "static":
            from model2vec import StaticModel
            _loaded[key] = StaticModel.from_pretrained(mid)
        else:
            from fastembed import TextEmbedding
            _loaded[key] = TextEmbedding(mid, threads=threads, cache_dir=str(cache_dir / "fastembed"))
    return _loaded[key]


def embed_raw(model: str, texts: list[str], cache_dir: Path, threads: int = 4) -> np.ndarray:
    kind, _ = MODELS[model]
    m = _load(model, cache_dir, threads)
    if kind == "static":
        E = np.asarray(m.encode(texts, use_multiprocessing=False), dtype=np.float32)
    else:
        tok = m.model.tokenizer
        tok.no_truncation()
        pieces, owner = [], []
        for i, t in enumerate(texts):
            ids = tok.encode(t, add_special_tokens=False).ids
            if len(ids) <= 510:
                pieces.append(t)
                owner.append(i)
                continue
            for s in range(0, len(ids), 192):
                pieces.append(tok.decode(ids[s:s + 256]))
                owner.append(i)
                if s + 256 >= len(ids):
                    break
        P = np.asarray(list(m.embed(pieces, batch_size=32)), dtype=np.float32)
        E = np.zeros((len(texts), P.shape[1]), dtype=np.float32)
        cnt = np.zeros(len(texts), dtype=np.float32)
        for p, o in zip(P, owner):
            E[o] += p
            cnt[o] += 1
        E /= np.maximum(cnt, 1)[:, None]
    return E / np.maximum(np.linalg.norm(E, axis=1, keepdims=True), 1e-9)


class ShaCache:
    """On-disk cache: one npz per model holding sha keys and the embedding matrix."""

    def __init__(self, cache_dir: str | Path):
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.hits = self.misses = 0

    def _file(self, model: str) -> Path:
        return self.dir / f"{model}.npz"

    def _read(self, model: str) -> dict[str, np.ndarray]:
        f = self._file(model)
        if not f.exists():
            return {}
        z = np.load(f, allow_pickle=False)
        return dict(zip(z["keys"].tolist(), z["emb"]))

    def embed(self, model: str, texts: list[str], threads: int = 4) -> np.ndarray:
        store = self._read(model)
        keys = [sha(model, t) for t in texts]
        missing = sorted({k: t for k, t in zip(keys, texts) if k not in store}.items())
        self.hits += len(texts) - len(missing)
        self.misses += len(missing)
        if missing:
            E = embed_raw(model, [t for _, t in missing], self.dir, threads)
            for (k, _), e in zip(missing, E):
                store[k] = e
            ks = sorted(store)
            np.savez(self._file(model), keys=np.array(ks), emb=np.vstack([store[k] for k in ks]))
        return np.vstack([store[k] for k in keys])


def time_cold(model: str, texts: list[str], cache_dir: Path, threads: int = 1, n: int = 100) -> float:
    """Single-thread ms per file to embed uncached text."""
    sample = texts[:n]
    embed_raw(model, sample[:4], cache_dir, threads)  # warm the session
    t = time.perf_counter()
    embed_raw(model, sample, cache_dir, threads)
    return 1000 * (time.perf_counter() - t) / len(sample)


def model_mb(model: str, cache_dir: Path) -> float:
    kind, mid = MODELS[model]
    stem = mid.split("/")[1].lower().replace("-", "_")
    tot = 0
    for p in Path(cache_dir).rglob("*"):
        if p.is_file() and p.suffix in (".onnx", ".safetensors", ".bin") and stem.split("_")[0] in str(p).lower():
            tot += p.stat().st_size
    return tot / 1e6
