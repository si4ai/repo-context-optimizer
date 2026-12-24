"""filter configuration and precision-vs-recall operating presets.

rco filters candidate results in agent discovery, concept scoring, and triage.
Every filter surface uses one shared model:

- preset: "recall" (default), "balanced", or "precision"
- threshold: optional global override in [0.0, 1.0]
- overrides: optional per-class threshold map (class_id -> float in [0.0, 1.0])

precision-vs-recall tradeoff:
- recall (default): prefers false positives over false negatives. rco is an
  agent discovery and context tool; missing a relevant file, symbol, or
  concept costs far more than surfacing one extra candidate for the agent to
  skim. Lower thresholds keep recall high.
- balanced: weights precision and recall equally (F1-oriented) for offline
  evaluation and general scoring.
- precision: prefers false negatives over false positives. Use for CI
  blockers, automated triggers, or action gates where a false positive causes
  spurious failures or alert fatigue.

precedence (highest to lowest):
1. CLI per-class override (--class-threshold CLASS=VALUE)
2. CLI global threshold (--threshold VALUE)
3. CLI preset (--filter-preset recall|balanced|precision)
4. rco.toml per-class override ([concepts.thresholds] / [filters.thresholds])
5. rco.toml global threshold ([concepts] / [filters] threshold)
6. rco.toml preset ([concepts] / [filters] preset)
7. Built-in default preset ("recall")
"""
from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from rco.core.output import UsageError

DEFAULT_PRESET = "recall"


@dataclass(frozen=True)
class FilterPreset:
    """operating point with explicit precision-vs-recall rationale."""

    name: str
    default_threshold: float
    names_threshold: float
    model_threshold: float
    preferred_error: str
    rationale: str


PRESETS: Mapping[str, FilterPreset] = {
    "recall": FilterPreset(
        name="recall",
        default_threshold=0.30,
        names_threshold=0.25,
        model_threshold=0.35,
        preferred_error="false_positive",
        rationale=(
            "recall-biased default for agent discovery and context retrieval; "
            "prefers false positives over false negatives so relevant candidates are not dropped"
        ),
    ),
    "balanced": FilterPreset(
        name="balanced",
        default_threshold=0.50,
        names_threshold=0.35,
        model_threshold=0.50,
        preferred_error="equal",
        rationale=(
            "balanced precision and recall (f1-oriented) for general scoring "
            "and offline benchmark evaluation"
        ),
    ),
    "precision": FilterPreset(
        name="precision",
        default_threshold=0.70,
        names_threshold=0.55,
        model_threshold=0.70,
        preferred_error="false_negative",
        rationale=(
            "precision-biased mode for ci blockers and automated action gates; "
            "prefers false negatives over false positives to avoid spurious triggers"
        ),
    ),
}

PRESET_NAMES: tuple[str, ...] = tuple(PRESETS.keys())

FILTER_HELP_TEXT = (
    "filter operating preset: recall (default; threshold 0.30, prefers false positives "
    "over false negatives so agent discovery does not miss relevant context), "
    "balanced (0.50, equal precision/recall), or precision (0.70, prefers false negatives "
    "for ci blockers and action gates). precedence: cli --class-threshold > cli --threshold "
    "> cli --filter-preset > rco.toml per-class > rco.toml threshold > rco.toml preset > recall."
)


def validate_preset(value: Any, where: str) -> str:
    """validate a preset name and return its normalized lowercase string."""
    if not isinstance(value, str) or value.strip().lower() not in PRESETS:
        choices = ", ".join(PRESET_NAMES)
        raise UsageError(f"{where}: preset must be one of {choices} (got {value!r})")
    return value.strip().lower()


def validate_threshold(value: Any, where: str) -> float:
    """validate a threshold value in [0.0, 1.0], rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise UsageError(f"{where}: threshold must be a number in [0.0, 1.0] (got {value!r})")
    num = float(value)
    if num != num or num < 0.0 or num > 1.0:
        raise UsageError(f"{where}: threshold must be in [0.0, 1.0] (got {value!r})")
    return num


def parse_class_threshold(spec: str) -> tuple[str, float]:
    """parse a CLI CLASS=VALUE override into (class_name, float_threshold)."""
    if "=" not in spec:
        raise UsageError(f"--class-threshold expects CLASS=VALUE (got {spec!r})")
    name, raw = spec.split("=", 1)
    name = name.strip()
    if not name:
        raise UsageError(f"--class-threshold class name cannot be empty (got {spec!r})")
    try:
        val = float(raw.strip())
    except ValueError:
        raise UsageError(f"--class-threshold value must be a number in [0.0, 1.0] (got {spec!r})") from None
    return name, validate_threshold(val, f"--class-threshold {name}")


def parse_class_thresholds(specs: Sequence[str] | None) -> dict[str, float]:
    """parse repeatable CLI --class-threshold specs; later entries win on duplicate keys."""
    out: dict[str, float] = {}
    for spec in specs or ():
        name, val = parse_class_threshold(spec)
        out[name] = val
    return out


@dataclass(frozen=True)
class FilterConfig:
    """resolved or configured filter policy for an rco checkout or command."""

    preset: str = DEFAULT_PRESET
    threshold: float | None = None
    overrides: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_preset(self.preset, "filter config")
        if self.threshold is not None:
            validate_threshold(self.threshold, "filter config")
        for key, val in self.overrides.items():
            if not isinstance(key, str) or not key.strip():
                raise UsageError(f"filter config: class override name must be a non-empty string (got {key!r})")
            validate_threshold(val, f"filter config thresholds.{key}")

    @property
    def preset_spec(self) -> FilterPreset:
        """The FilterPreset definition for this config's active preset."""
        return PRESETS[self.preset]

    def base_threshold(self) -> float:
        """global threshold: explicit override if set, else the active preset default."""
        if self.threshold is not None:
            return self.threshold
        return self.preset_spec.default_threshold

    def threshold_for(self, label: str | None = None) -> float:
        """effective threshold for a class label (or the global threshold if label is None)."""
        if label is not None and label in self.overrides:
            return self.overrides[label]
        return self.base_threshold()

    def names_threshold_for(self, label: str | None = None) -> float:
        """Effective threshold for name/hint scorers (respects per-class and global overrides)."""
        if label is not None and label in self.overrides:
            return self.overrides[label]
        if self.threshold is not None:
            return self.threshold
        return self.preset_spec.names_threshold

    def model_threshold_for(self, label: str | None = None) -> float:
        """Effective threshold for learned/embedding scorers (respects overrides)."""
        if label is not None and label in self.overrides:
            return self.overrides[label]
        if self.threshold is not None:
            return self.threshold
        return self.preset_spec.model_threshold

    def should_keep(self, score: float, label: str | None = None) -> bool:
        """return True when score meets or exceeds the effective threshold for label."""
        return score >= self.threshold_for(label)

    def resolve(
        self,
        cli_preset: str | None = None,
        cli_threshold: float | None = None,
        cli_overrides: Mapping[str, float] | None = None,
    ) -> "FilterConfig":
        """apply CLI overrides on top of this config with documented precedence.

        Precedence:
          cli_overrides[label] > cli_threshold > cli_preset > config.overrides[label]
          > config.threshold > config.preset > recall default.
        """
        preset = validate_preset(cli_preset, "--filter-preset") if cli_preset is not None else self.preset
        if cli_threshold is not None:
            threshold: float | None = validate_threshold(cli_threshold, "--threshold")
            # A CLI global threshold overrides rco.toml per-class overrides,
            # while explicit CLI per-class overrides still win.
            overrides: dict[str, float] = {}
        elif cli_preset is not None:
            # A CLI preset overrides rco.toml's preset and global threshold;
            # rco.toml per-class overrides remain unless overridden on CLI.
            threshold = None
            overrides = dict(self.overrides)
        else:
            threshold = self.threshold
            overrides = dict(self.overrides)

        if cli_overrides:
            for key, val in cli_overrides.items():
                overrides[key] = validate_threshold(val, f"--class-threshold {key}")

        return FilterConfig(preset=preset, threshold=threshold, overrides=overrides)

    def describe(self) -> dict[str, Any]:
        """structured summary for JSON output, diagnostics, or reports."""
        spec = self.preset_spec
        return {
            "preset": self.preset,
            "default_threshold": self.base_threshold(),
            "names_threshold": self.names_threshold_for(),
            "model_threshold": self.model_threshold_for(),
            "preferred_error": spec.preferred_error,
            "rationale": spec.rationale,
            "overrides": dict(sorted(self.overrides.items())),
        }


def parse_filter_table(raw: Any, where: str) -> tuple[str | None, float | None, dict[str, float]]:
    """Parse a [filters] or [concepts] TOML table into (preset, threshold, overrides)."""
    if not isinstance(raw, dict):
        raise UsageError(f"{where} must be a table")
    preset: str | None = None
    if "preset" in raw:
        preset = validate_preset(raw["preset"], f"{where} preset")
    threshold: float | None = None
    if "threshold" in raw:
        threshold = validate_threshold(raw["threshold"], f"{where} threshold")
    overrides: dict[str, float] = {}
    if "thresholds" in raw:
        tbl = raw["thresholds"]
        if not isinstance(tbl, dict):
            raise UsageError(f"{where}.thresholds must be a table of class = float")
        for key, val in tbl.items():
            if not isinstance(key, str) or not key.strip():
                raise UsageError(f"{where}.thresholds keys must be non-empty strings")
            overrides[key.strip()] = validate_threshold(val, f"{where}.thresholds.{key}")
    return preset, threshold, overrides


def merge_filter_configs(
    base: FilterConfig,
    preset: str | None,
    threshold: float | None,
    overrides: Mapping[str, float],
) -> FilterConfig:
    """layer a section (such as [concepts]) on top of a base FilterConfig (such as [filters])."""
    merged_preset = preset if preset is not None else base.preset
    if threshold is not None:
        merged_threshold: float | None = threshold
    elif preset is not None:
        merged_threshold = None
    else:
        merged_threshold = base.threshold
    merged_overrides = dict(base.overrides)
    merged_overrides.update(overrides)
    return FilterConfig(preset=merged_preset, threshold=merged_threshold, overrides=merged_overrides)


def check_cli_filters(repo: Path, *, preset: str | None, threshold: float | None,
                      class_thresholds: Sequence[str]) -> None:
    """validate the CLI filter options (--filter-preset, --threshold, --class-threshold)
    against the repo's rco.toml filters; raises UsageError on a bad value. Does nothing
    when no filter option is given."""
    if preset is None and threshold is None and not class_thresholds:
        return
    from rco.core import config
    config.load(repo).filters.resolve(
        cli_preset=preset,
        cli_threshold=threshold,
        cli_overrides=parse_class_thresholds(class_thresholds),
    )


def resolve_search_filters(repo: Path, *, preset: str | None, threshold: float | None,
                           class_thresholds: Sequence[str]) -> FilterConfig:
    """the resolved [filters] policy for rco map --search: rco.toml [filters] with the CLI
    --filter-preset, --threshold and --class-threshold layered on top by the documented precedence."""
    from rco.core import config
    return config.load(repo).filters.resolve(
        cli_preset=preset,
        cli_threshold=threshold,
        cli_overrides=parse_class_thresholds(class_thresholds),
    )


def search_keep(cfg: FilterConfig):
    """a keep(node, score) predicate for maplookup.search: keep a hit when its match score
    meets the threshold for its node kind (the per-class key of --class-threshold)."""
    def keep(node, score: float) -> bool:
        return cfg.should_keep(score, node.get("kind"))
    return keep
