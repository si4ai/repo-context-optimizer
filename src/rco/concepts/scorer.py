"""concept scorer wiring rco to optional hybrid-classifier daemon or in-process catalog.

precision-vs-recall tradeoff:
rco is an agent discovery and context retrieval tool. missing a relevant code
concept (false negative) hides files the agent needs, while surfacing one extra
candidate (false positive) is cheap to skim. therefore ConceptScorer defaults
to the "recall" preset from rco.core.filters (model threshold 0.35, global
threshold 0.30, preferring false positives over false negatives). callers can
override the preset or per-class thresholds via [concepts] / [concepts.thresholds]
in rco.toml or explicit FilterConfig overrides.

stack selection:
defaults to "prototype" (step 2 prototype-similarity head). the "linear" head
(step 3) is opt-in via stack="linear".
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from rco.concepts.items import ConceptItem
from rco.core.config import Config
from rco.core.filters import FilterConfig
from rco.core.model_warm import ModelCache, ModelKey
from rco.core.output import UsageError

DEFAULT_CLASSIFIER = "rco_concepts"
DEFAULT_STACK = "prototype"
SUPPORTED_STACKS: tuple[str, ...] = ("prototype", "linear")
INSTALL_HINT = (
    "hybrid-classifier is not installed; install with: "
    "pip install 'repo-context-optimizer[concepts]'"
)


@dataclass(frozen=True)
class ConceptResult:
    """scored concept output for one file or module item."""

    item_id: str
    scores: Mapping[str, float]
    accepted_labels: tuple[str, ...]
    decisions: Mapping[str, str]
    backend: str
    preset: str
    stack: str
    note: str = ""


def _import_hc() -> tuple[Any, Any, Any, Any] | None:
    """lazily import hybrid_classifier runtime symbols; return None when not installed."""
    try:
        models_mod = importlib.import_module("hybrid_classifier.models")
        daemon_mod = importlib.import_module("hybrid_classifier.daemon.client")
        catalog_mod = importlib.import_module("hybrid_classifier.runtime.catalog")
        loader_mod = importlib.import_module("hybrid_classifier.config.loader")
    except ImportError:
        return None
    return (
        models_mod.Item,
        daemon_mod.DaemonClient,
        catalog_mod.ClassifierCatalog,
        loader_mod.load_config,
    )


def _to_backend_item(item: Any, hc_item_cls: Any | None) -> Any:
    item_id = getattr(item, "id", "")
    text = getattr(item, "text", "")
    meta = dict(getattr(item, "metadata", {}) or {})
    sha = getattr(item, "content_sha", "")
    if hc_item_cls is not None:
        if isinstance(item, hc_item_cls):
            return item
        kwargs: dict[str, Any] = {"id": item_id, "text": text, "metadata": meta}
        if sha:
            kwargs["content_sha"] = sha
        return hc_item_cls(**kwargs)
    if isinstance(item, ConceptItem):
        return item
    return item


def _apply_filter_policy(
    raw_scores: Mapping[str, float],
    cfg: FilterConfig,
) -> tuple[dict[str, float], tuple[str, ...], dict[str, str]]:
    """apply rco FilterConfig preset and per-class overrides to raw label scores."""
    scores = {k: float(raw_scores[k]) for k in sorted(raw_scores)}
    accepted: list[str] = []
    decisions: dict[str, str] = {}
    for label, score in scores.items():
        thresh = cfg.model_threshold_for(label)
        if score >= thresh:
            accepted.append(label)
            decisions[label] = "accept"
        else:
            decisions[label] = "reject"
    return scores, tuple(accepted), decisions


def _extract_scores(pred: Any) -> dict[str, float]:
    raw = getattr(pred, "scores", None)
    if isinstance(raw, Mapping):
        return {str(k): float(v) for k, v in raw.items()}
    if isinstance(pred, Mapping) and isinstance(pred.get("scores"), Mapping):
        return {str(k): float(v) for k, v in pred["scores"].items()}
    return {}


def _extract_item_id(pred: Any, fallback_id: str) -> str:
    pid = getattr(pred, "item_id", None)
    if isinstance(pid, str) and pid:
        return pid
    if isinstance(pred, Mapping) and isinstance(pred.get("item_id"), str) and pred["item_id"]:
        return pred["item_id"]
    return fallback_id


@dataclass
class ConceptScorer:
    """scores rco file/module items via hc serve, in-process catalog, or clean fallback."""

    classifier_name: str = DEFAULT_CLASSIFIER
    filter_config: FilterConfig = field(default_factory=FilterConfig)
    stack: str = DEFAULT_STACK
    daemon_url: str | None = None
    config_path: Path | None = None
    model_cache: ModelCache = field(default_factory=lambda: ModelCache(max_models=4))
    signal_adapter: Any | None = None
    daemon_client: Any | None = None
    catalog: Any | None = None
    allow_judge: bool = False
    daemon_timeout_s: float = 15.0

    def __post_init__(self) -> None:
        norm_stack = self.stack.strip().lower()
        if norm_stack not in SUPPORTED_STACKS:
            choices = ", ".join(SUPPORTED_STACKS)
            raise UsageError(f"concepts stack must be one of {choices} (got {self.stack!r})")
        self.stack = norm_stack

    @classmethod
    def from_rco_config(
        cls,
        cfg: Config,
        *,
        classifier_name: str = DEFAULT_CLASSIFIER,
        stack: str = DEFAULT_STACK,
        daemon_url: str | None = None,
        config_path: Path | None = None,
        model_cache: ModelCache | None = None,
        signal_adapter: Any | None = None,
        allow_judge: bool = False,
    ) -> "ConceptScorer":
        """construct a ConceptScorer from a parsed rco.core.config.Config."""
        return cls(
            classifier_name=classifier_name,
            filter_config=cfg.concepts,
            stack=stack,
            daemon_url=daemon_url,
            config_path=config_path,
            model_cache=model_cache if model_cache is not None else ModelCache(max_models=4),
            signal_adapter=signal_adapter,
            allow_judge=allow_judge,
        )

    def _try_daemon(
        self,
        items: Sequence[Any],
        profile: str,
        hc_symbols: tuple[Any, Any, Any, Any] | None,
    ) -> tuple[list[Any] | None, str]:
        client = self.daemon_client
        if client is None and self.daemon_url and hc_symbols is not None:
            _, daemon_cls, _, _ = hc_symbols
            client = daemon_cls(self.daemon_url, timeout_s=self.daemon_timeout_s)
        if client is None:
            return None, ""
        try:
            if hasattr(client, "health"):
                client.health()
            if hasattr(client, "classify"):
                preds = client.classify(
                    self.classifier_name,
                    items,
                    profiles=(profile,),
                    allow_judge=self.allow_judge,
                )
            else:
                preds = client.predict(
                    self.classifier_name,
                    items,
                    profile=profile,
                    allow_judge=self.allow_judge,
                )
            return list(preds), ""
        except Exception as exc:
            return None, f"daemon unavailable ({exc}); fell back to in-process"

    def _load_in_process_catalog(self, hc_symbols: tuple[Any, Any, Any, Any]) -> Any:
        _, _, catalog_cls, load_cfg = hc_symbols
        key = ModelKey(
            name=f"hc_catalog:{self.classifier_name}:{self.config_path or 'default'}",
            revision=self.stack,
            device="cpu",
            dtype="float32",
        )

        def _loader() -> Any:
            if self.config_path is None:
                raise UsageError("concepts in-process scoring requires config_path when no catalog is provided")
            cat_cfg = load_cfg(self.config_path)
            cat = catalog_cls(cat_cfg)
            if self.signal_adapter is not None and hasattr(cat, "set_feature_adapter"):
                cat.set_feature_adapter(self.classifier_name, self.signal_adapter)
            return cat

        return self.model_cache.get_or_load(key, _loader)

    def _run_in_process(
        self,
        items: Sequence[Any],
        profile: str,
        hc_symbols: tuple[Any, Any, Any, Any] | None,
    ) -> list[Any]:
        cat = self.catalog
        if cat is None:
            assert hc_symbols is not None
            cat = self._load_in_process_catalog(hc_symbols)
        elif self.signal_adapter is not None and hasattr(cat, "set_feature_adapter"):
            cat.set_feature_adapter(self.classifier_name, self.signal_adapter)

        if hasattr(cat, "load"):
            handle = cat.load(self.classifier_name)
            return list(handle.predict(items, profiles=(profile,), allow_judge=self.allow_judge))
        return list(
            cat.predict(
                self.classifier_name,
                items,
                profile=profile,
                allow_judge=self.allow_judge,
            )
        )

    def score(
        self,
        items: Sequence[Any],
        *,
        filter_config: FilterConfig | None = None,
    ) -> tuple[ConceptResult, ...]:
        """score items deterministically with daemon -> in-process -> unavailable fallback."""
        cfg = filter_config if filter_config is not None else self.filter_config
        if not items:
            return ()

        adapted = (
            self.signal_adapter.adapt_items(items)
            if self.signal_adapter is not None
            else list(items)
        )
        hc_symbols = _import_hc()
        hc_item_cls = hc_symbols[0] if hc_symbols is not None else None
        backend_items = [_to_backend_item(it, hc_item_cls) for it in adapted]

        # 1. prefer warm hc serve daemon when configured or injected
        daemon_preds, daemon_note = self._try_daemon(backend_items, cfg.preset, hc_symbols)
        if daemon_preds is not None:
            return self._build_results(backend_items, daemon_preds, cfg, backend="daemon", note="")

        # 2. fall back to in-process ClassifierCatalog (cached via rco ModelCache)
        if self.catalog is not None or (hc_symbols is not None and self.config_path is not None):
            inproc_preds = self._run_in_process(backend_items, cfg.preset, hc_symbols)
            return self._build_results(
                backend_items,
                inproc_preds,
                cfg,
                backend="in_process",
                note=daemon_note,
            )

        # 3. clean fallback when hybrid-classifier extra is missing (or unconfigured)
        note = INSTALL_HINT if hc_symbols is None else (
            daemon_note or "no daemon_url or config_path configured for concept scoring"
        )
        return tuple(
            ConceptResult(
                item_id=str(getattr(it, "id", "")),
                scores={},
                accepted_labels=(),
                decisions={},
                backend="unavailable",
                preset=cfg.preset,
                stack=self.stack,
                note=note,
            )
            for it in backend_items
        )

    def _build_results(
        self,
        items: Sequence[Any],
        preds: Sequence[Any],
        cfg: FilterConfig,
        *,
        backend: str,
        note: str,
    ) -> tuple[ConceptResult, ...]:
        out: list[ConceptResult] = []
        for idx, pred in enumerate(preds):
            fallback_id = str(getattr(items[idx], "id", "")) if idx < len(items) else ""
            item_id = _extract_item_id(pred, fallback_id)
            raw_scores = _extract_scores(pred)
            scores, accepted, decisions = _apply_filter_policy(raw_scores, cfg)
            out.append(
                ConceptResult(
                    item_id=item_id,
                    scores=scores,
                    accepted_labels=accepted,
                    decisions=decisions,
                    backend=backend,
                    preset=cfg.preset,
                    stack=self.stack,
                    note=note,
                )
            )
        return tuple(out)
