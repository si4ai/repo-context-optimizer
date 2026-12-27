"""concept scorer wiring rco to optional hybrid-classifier daemon or in-process catalog.

precision-vs-recall tradeoff:
rco is an agent discovery and context retrieval tool. missing a relevant code
concept (false negative) hides files the agent needs, while surfacing one extra
candidate (false positive) is cheap to skim. therefore ConceptScorer defaults
to the "recall" profile, which is recall-biased (prefers false positives over
false negatives). "balanced" weighs both errors equally and "precision" prefers
false negatives.

operating point ownership:
the decision for each label comes from the hybrid-classifier (hc) profile band
of the requested profile, including its gray-zone fallback and any judge
verdict, so rco reports the same accepted labels as `hc predict` for that
profile. rco [concepts] threshold and [concepts.thresholds] per-class values
are explicit caller overrides: when set, they replace the hc band with a single
cutoff on the raw scores (score >= cutoff accepts, otherwise rejects; no gray
zone). the [concepts] preset only selects which hc profile is read.

head selection:
the trained hc artifact owns its head. ConceptResult.stack reports the head the
artifact actually loaded ("prototype" or "linear"), not a caller choice.

adapter:
raw items go to the in-process catalog, which applies the registered
RcoSignalAdapter exactly once. the remote daemon cannot receive a python
adapter, so daemon requests carry text rendered once by the same adapter
(idempotent, so pre-rendered rows are not rendered twice).
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path
from typing import Any, Mapping, Sequence

from rco.concepts.items import ConceptItem
from rco.core.config import Config
from rco.core.filters import FilterConfig
from rco.core.model_warm import ModelCache, ModelKey
from rco.core.output import UsageError

DEFAULT_CLASSIFIER = "rco_concepts"
HC_PROFILES: tuple[str, ...] = ("recall", "balanced", "precision")
PACKAGED_CONFIG_NAME = "hybrid-classifier.toml"
_HEAD_STACKS: Mapping[str, str] = {"prototype": "prototype", "linear_logistic": "linear"}
INSTALL_HINT = (
    "hybrid-classifier is not installed; install with: "
    "pip install 'repo-context-optimizer[concepts]'"
)
MISSING_ARTIFACT_HINT = (
    "no trained hybrid-classifier artifact for classifier {name!r} under the config's "
    "artifact_dir; train one with: hc train --config CONFIG --classifier {name} --input train.jsonl"
)


def packaged_config_path() -> Path:
    """path of the packaged rco_concepts hybrid-classifier config (profiles, judge, miner)."""
    return Path(str(resources.files("rco.concepts").joinpath(PACKAGED_CONFIG_NAME)))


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
    gray_labels: tuple[str, ...] = ()
    verdict: Any | None = None
    artifact_version: str = ""


@dataclass(frozen=True)
class _HcSymbols:
    item_cls: Any
    daemon_cls: Any
    catalog_cls: Any
    load_config: Any
    version: str


def _import_hc() -> _HcSymbols | None:
    """lazily import hybrid_classifier runtime symbols; return None when not installed."""
    try:
        hc_mod = importlib.import_module("hybrid_classifier")
        models_mod = importlib.import_module("hybrid_classifier.models")
        daemon_mod = importlib.import_module("hybrid_classifier.daemon.client")
        catalog_mod = importlib.import_module("hybrid_classifier.runtime.catalog")
        loader_mod = importlib.import_module("hybrid_classifier.config.loader")
    except ImportError:
        return None
    return _HcSymbols(
        item_cls=models_mod.Item,
        daemon_cls=daemon_mod.DaemonClient,
        catalog_cls=catalog_mod.ClassifierCatalog,
        load_config=loader_mod.load_config,
        version=str(getattr(hc_mod, "__version__", "")),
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


def _with_text(item: Any, text: str) -> Any:
    try:
        return replace(item, text=text)
    except TypeError:
        return item


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _extract_scores(pred: Any) -> dict[str, float]:
    raw = _get(pred, "scores", None)
    if isinstance(raw, Mapping):
        return {str(k): float(raw[k]) for k in sorted(raw)}
    return {}


def _extract_item_id(pred: Any, fallback_id: str) -> str:
    pid = _get(pred, "item_id", None)
    if isinstance(pid, str) and pid:
        return pid
    return fallback_id


def _has_explicit_override(cfg: FilterConfig) -> bool:
    """true when the caller set an rco threshold or per-class thresholds."""
    return cfg.threshold is not None or bool(cfg.overrides)


def _apply_override(
    scores: Mapping[str, float],
    cfg: FilterConfig,
) -> tuple[tuple[str, ...], dict[str, str]]:
    """explicit rco cutoff replacing the hc band: score >= cutoff accepts."""
    decisions: dict[str, str] = {}
    accepted: list[str] = []
    for label in sorted(scores):
        if scores[label] >= cfg.threshold_for(label):
            accepted.append(label)
            decisions[label] = "accept"
        else:
            decisions[label] = "reject"
    return tuple(accepted), decisions


def _stack_of_head(head: Any) -> str:
    name = str(getattr(head, "name", "") or "")
    return _HEAD_STACKS.get(name, name)


@dataclass
class ConceptScorer:
    """scores rco file/module items via hc serve, in-process catalog, or clean fallback."""

    classifier_name: str = DEFAULT_CLASSIFIER
    filter_config: FilterConfig = field(default_factory=FilterConfig)
    daemon_url: str | None = None
    config_path: Path | None = None
    model_cache: ModelCache = field(default_factory=lambda: ModelCache(max_models=4))
    signal_adapter: Any | None = None
    daemon_client: Any | None = None
    catalog: Any | None = None
    allow_judge: bool = False
    daemon_timeout_s: float = 15.0
    # shadow mode, stage 1 (rco.models.rco_concepts.shadow): "shadow" logs the
    # external rco_concepts candidate beside the live result; None reads
    # RCO_CONCEPTS_CLASSIFIER_MODE (default off). the returned results never change.
    shadow_mode: str | None = None
    shadow_model: Path | None = None
    shadow_log: Path | None = None

    @classmethod
    def from_rco_config(
        cls,
        cfg: Config,
        *,
        classifier_name: str = DEFAULT_CLASSIFIER,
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
            daemon_url=daemon_url,
            config_path=config_path,
            model_cache=model_cache if model_cache is not None else ModelCache(max_models=4),
            signal_adapter=signal_adapter,
            allow_judge=allow_judge,
        )

    def _daemon_items(self, items: Sequence[Any]) -> list[Any]:
        if self.signal_adapter is None:
            return list(items)
        return [
            _with_text(it, self.signal_adapter.to_text(it))
            for it in items
        ]

    def _try_daemon(
        self,
        items: Sequence[Any],
        profile: str,
        hc: _HcSymbols | None,
    ) -> tuple[list[Any] | None, str]:
        client = self.daemon_client
        if client is None and self.daemon_url and hc is not None:
            client = hc.daemon_cls(self.daemon_url, timeout_s=self.daemon_timeout_s)
        if client is None:
            return None, ""
        try:
            if hasattr(client, "health"):
                client.health()
            request_items = self._daemon_items(items)
            if hasattr(client, "classify"):
                preds = client.classify(
                    self.classifier_name,
                    request_items,
                    profiles=(profile,),
                    allow_judge=self.allow_judge,
                )
            else:
                preds = client.predict(
                    self.classifier_name,
                    request_items,
                    profile=profile,
                    allow_judge=self.allow_judge,
                )
            return list(preds), ""
        except Exception as exc:
            return None, f"daemon unavailable ({exc}); fell back to in-process"

    def _load_in_process_catalog(self, hc: _HcSymbols) -> Any:
        key = ModelKey(
            name=f"hc_catalog:{self.classifier_name}:{self.config_path or 'default'}",
            revision=hc.version or "unknown",
            device="cpu",
            dtype="float32",
        )

        def _loader() -> Any:
            if self.config_path is None:
                raise UsageError(
                    "concepts in-process scoring requires config_path when no catalog is provided; "
                    "pass config_path=rco.concepts.scorer.packaged_config_path() for the packaged "
                    "rco_concepts config"
                )
            cat_cfg = hc.load_config(self.config_path)
            cat = hc.catalog_cls(cat_cfg)
            if self.signal_adapter is not None and hasattr(cat, "set_feature_adapter"):
                cat.set_feature_adapter(self.classifier_name, self.signal_adapter)
            return cat

        return self.model_cache.get_or_load(key, _loader)

    def _run_in_process(
        self,
        items: Sequence[Any],
        profile: str,
        hc: _HcSymbols | None,
    ) -> tuple[list[Any], str, str]:
        """return (predictions, artifact head stack, note). empty predictions with a note
        means the backend is unusable (for example no trained artifact)."""
        cat = self.catalog
        if cat is None:
            assert hc is not None
            cat = self._load_in_process_catalog(hc)
        elif self.signal_adapter is not None and hasattr(cat, "set_feature_adapter"):
            cat.set_feature_adapter(self.classifier_name, self.signal_adapter)

        if hasattr(cat, "load"):
            handle = cat.load(self.classifier_name)
            if getattr(handle, "artifact_version", "") == "unfitted":
                return [], "", MISSING_ARTIFACT_HINT.format(name=self.classifier_name)
            try:
                preds = list(handle.predict(items, profiles=(profile,), allow_judge=self.allow_judge))
            except RuntimeError as exc:
                if "fitted" in str(exc):
                    return [], "", MISSING_ARTIFACT_HINT.format(name=self.classifier_name)
                raise
            return preds, _stack_of_head(getattr(handle, "head", None)), ""
        preds = list(
            cat.predict(
                self.classifier_name,
                items,
                profile=profile,
                allow_judge=self.allow_judge,
            )
        )
        return preds, "", ""

    def _unavailable(
        self,
        items: Sequence[Any],
        cfg: FilterConfig,
        note: str,
    ) -> tuple[ConceptResult, ...]:
        return tuple(
            ConceptResult(
                item_id=str(getattr(it, "id", "")),
                scores={},
                accepted_labels=(),
                decisions={},
                backend="unavailable",
                preset=cfg.preset,
                stack="",
                note=note,
            )
            for it in items
        )

    def score(
        self,
        items: Sequence[Any],
        *,
        filter_config: FilterConfig | None = None,
    ) -> tuple[ConceptResult, ...]:
        """score items deterministically with daemon -> in-process -> unavailable fallback.

        in shadow mode the external rco_concepts candidate is logged beside the
        result afterwards; the returned results are the live ones, unchanged.
        """
        results = self._score_live(items, filter_config=filter_config)
        if items:
            self._record_shadow(items, results)
        return results

    def _record_shadow(self, items: Sequence[Any], results: tuple[ConceptResult, ...]) -> None:
        try:
            from rco.models.rco_concepts import shadow
            if shadow.resolve_mode(self.shadow_mode) != "shadow":
                return
            shadow.record_shadow(items, results, self.signal_adapter,
                                 str(self.shadow_model) if self.shadow_model else None,
                                 self.shadow_log)
        except Exception as e:  # shadow must never change the live result
            from rco.core import textio
            textio.Output.stderr(f"rco concepts: shadow classifier skipped ({type(e).__name__}: {e}); "
                                 "the live concept result is unchanged")

    def _score_live(
        self,
        items: Sequence[Any],
        *,
        filter_config: FilterConfig | None = None,
    ) -> tuple[ConceptResult, ...]:
        """the live scoring path: daemon -> in-process -> unavailable fallback."""
        cfg = filter_config if filter_config is not None else self.filter_config
        if not items:
            return ()

        hc = _import_hc()
        hc_item_cls = hc.item_cls if hc is not None else None
        # raw items: the in-process catalog applies the registered adapter once
        backend_items = [_to_backend_item(it, hc_item_cls) for it in items]

        # 1. prefer warm hc serve daemon when configured or injected
        daemon_preds, daemon_note = self._try_daemon(backend_items, cfg.preset, hc)
        if daemon_preds is not None:
            return self._build_results(backend_items, daemon_preds, cfg, backend="daemon", note="", stack="")

        # 2. fall back to in-process ClassifierCatalog (cached via rco ModelCache)
        if self.catalog is not None or (hc is not None and self.config_path is not None):
            try:
                inproc_preds, stack, unusable = self._run_in_process(backend_items, cfg.preset, hc)
            except (KeyError, FileNotFoundError, ValueError) as exc:
                inproc_preds, stack, unusable = [], "", f"in-process concept scoring failed: {exc}"
            if unusable:
                note = f"{daemon_note}; {unusable}" if daemon_note else unusable
                return self._unavailable(backend_items, cfg, note)
            return self._build_results(
                backend_items,
                inproc_preds,
                cfg,
                backend="in_process",
                note=daemon_note,
                stack=stack,
            )

        # 3. clean fallback when hybrid-classifier extra is missing (or unconfigured)
        note = INSTALL_HINT if hc is None else (
            daemon_note or "no daemon_url or config_path configured for concept scoring"
        )
        return self._unavailable(backend_items, cfg, note)

    def _build_results(
        self,
        items: Sequence[Any],
        preds: Sequence[Any],
        cfg: FilterConfig,
        *,
        backend: str,
        note: str,
        stack: str,
    ) -> tuple[ConceptResult, ...]:
        out: list[ConceptResult] = []
        override = _has_explicit_override(cfg)
        for idx, pred in enumerate(preds):
            fallback_id = str(getattr(items[idx], "id", "")) if idx < len(items) else ""
            item_id = _extract_item_id(pred, fallback_id)
            scores = _extract_scores(pred)
            by_profile = _get(pred, "by_profile", None) or {}
            decision = by_profile.get(cfg.preset) if isinstance(by_profile, Mapping) else None
            if decision is None:
                available = ", ".join(sorted(by_profile)) if isinstance(by_profile, Mapping) and by_profile else "none"
                raise UsageError(
                    f"hybrid-classifier prediction for {item_id!r} has no profile {cfg.preset!r} "
                    f"(available: {available}); request one of {', '.join(HC_PROFILES)} and make sure "
                    "the artifact was trained with that profile"
                )
            gray = tuple(str(g) for g in (_get(decision, "gray_labels", ()) or ()))
            verdict = _get(decision, "verdict", None)
            if override:
                accepted, decisions = _apply_override(scores, cfg)
                result_note = _join_note(note, "rco threshold override replaced the hc profile band")
            else:
                accepted = tuple(sorted(str(a) for a in (_get(decision, "accepted_labels", ()) or ())))
                raw_dec = _get(decision, "decisions", {}) or {}
                decisions = {str(k): str(raw_dec[k]) for k in sorted(raw_dec)}
                result_note = note
            out.append(
                ConceptResult(
                    item_id=item_id,
                    scores=scores,
                    accepted_labels=accepted,
                    decisions=decisions,
                    backend=backend,
                    preset=cfg.preset,
                    stack=stack,
                    note=result_note,
                    gray_labels=gray,
                    verdict=verdict,
                    artifact_version=str(_get(pred, "artifact_version", "") or ""),
                )
            )
        return tuple(out)


def _join_note(note: str, extra: str) -> str:
    return f"{note}; {extra}" if note else extra
