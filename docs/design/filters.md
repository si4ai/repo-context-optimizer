# Tunable filters and warm model preloading

rco exposes one shared filter configuration in `rco.toml` (`[filters]` and
`[concepts]`) and on the CLI (`--filter-preset`, `--threshold`,
`--class-threshold`), plus a thread-safe warm model cache
(`rco.core.model_warm`).

## Precision-vs-recall tradeoff

Every filter chooses which kind of error is cheaper:

| Preset | Default threshold | Names threshold | Model threshold | Preferred error | When to use |
|---|---:|---:|---:|---|---|
| `recall` (default) | `0.30` | `0.25` | `0.35` | false positive | Agent discovery and context lookup: missing a relevant file, symbol, or concept costs far more than skimming one extra candidate. |
| `balanced` | `0.50` | `0.35` | `0.50` | equal | General scoring and offline F1 benchmark evaluation. |
| `precision` | `0.70` | `0.55` | `0.70` | false negative | CI blockers, automated triggers, and action gates where false positives cause spurious failures or alert fatigue. |

Why `rco` defaults to `recall`: `rco` feeds context to coding agents. A false
negative (hiding a relevant module, test, or concept) sends the agent down a
blind search or causes a missed edit; a false positive costs one extra line in
the context window. Switch to `precision` when wiring `rco` into a hard CI
blocker or automated trigger.

## `rco.toml` configuration

```toml
[filters]
preset = "recall"            # recall (default) | balanced | precision
# threshold = 0.30           # optional global override in [0.0, 1.0]

[filters.thresholds]         # optional per-class overrides in [0.0, 1.0]
"xcut.authn" = 0.25

[concepts]                   # optional; inherits [filters] and overrides it
# preset = "balanced"
# threshold = 0.45

[concepts.thresholds]
"cs.ml" = 0.45
```

All thresholds are validated to be numbers in `[0.0, 1.0]` (booleans are
rejected). Invalid values are a usage error (exit 2), matching the rest of
`rco.toml`.

## Precedence (highest to lowest)

1. CLI per-class override (`--class-threshold CLASS=VALUE`, repeatable)
2. CLI global threshold (`--threshold VALUE`)
3. CLI preset (`--filter-preset recall|balanced|precision`)
4. `rco.toml` per-class override (`[concepts.thresholds]` over `[filters.thresholds]`)
5. `rco.toml` global threshold (`[concepts] threshold` over `[filters] threshold`)
6. `rco.toml` preset (`[concepts] preset` over `[filters] preset`)
7. Built-in default preset (`recall`)

## `rco map --search` hit filtering

`--search REGEX` scores each hit by how closely it matches, then keeps the hit
when its score meets the resolved threshold for its node `kind` (the per-class
key of `--class-threshold KIND=FLOAT` and `[filters.thresholds]`):

| Match | Score |
|---|---:|
| the name is the pattern itself | `1.00` |
| the regex matches the whole name | `0.90` |
| the regex matches the name from its first character | `0.80` |
| the regex matches elsewhere in the name | `0.55` |
| only the node's module matches | `0.40` |

Every score is at least `0.40`, above the `recall` default `0.30`, so the
default (and any threshold at or below `0.40`) returns the same hits as an
unfiltered search: recall stays favored for agent discovery. `balanced`
(`0.50`) drops module-only hits, and `precision` (`0.70`) also drops names
matched mid-word, preferring false negatives for gated uses. `--list` and
`--get` are exact lookups and are not filtered. The same filter applies to
`--search` combined with `--docs` or `--doc-text`.

## Warm model preloading and preloaded store

- **Model and artifact cache (`rco.core.model_warm`):** `ModelCache` keeps
  loaded models and parsed JSON artifacts warm by normalized
  `ModelKey(name, revision, device, dtype)` with per-key locking (so
  concurrent callers load a model at most once while distinct keys warm in
  parallel) and bounded LRU eviction. `load_json_artifact(path)` keys by
  resolved path, `mtime_ns`, and byte size so repeated concept-scoring calls
  skip re-parsing unchanged files while automatically invalidating on edits.
- **Preloaded map store (`rco map --preload`):** verified on `release/0.4.2`
  over 5 alternating runs of `rco map --search config` with fresh caches:
  median `2.230 s` with no store vs `0.499 s` right after `rco map --preload`
  (4.47x faster; stored trees and module edges are read directly without
  rescanning unchanged files).
