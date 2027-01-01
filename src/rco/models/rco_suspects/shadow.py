"""shadow mode, stage 1, for rco suspects: --classifier-mode shadow.

The rule-based rco suspects stays the only decision maker. When shadow mode is
on, the bundled rco_suspects v0004 model scores the same scanned tree beside
it, and one JSON line per run is appended to the shadow log:

  {"input_hash", "status_quo_decision", "classifier_pred", "confidence", "latency_ms"}

The report, stdout and exit code never change. A shadow failure (unreadable
model, unwritable log) prints one stderr note and leaves the report as is.

Precision vs recall: the shadow model decides with its recall profile, which
accepts gray items, so it prefers a false positive (one extra sample to read)
over a false negative (a missed malicious sample). The rule-based scan is a
candidate list with the same recall bias.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from rco.core import textio

MODES = ("off", "shadow")
DEFAULT_LOG = ".rco/shadow/rco_suspects.jsonl"
ENV_MODE = "RCO_SUSPECTS_CLASSIFIER_MODE"
ENV_LOG = "RCO_SUSPECTS_SHADOW_LOG"


def resolve_mode(mode: str | None) -> str:
    if mode is None:
        mode = os.environ.get(ENV_MODE) or "shadow"
    if mode not in MODES:
        raise ValueError(f"--classifier-mode is off or shadow, not {mode!r}")
    return mode
FIELDS = ("input_hash", "status_quo_decision", "classifier_pred", "confidence", "latency_ms")


def input_hash(mode: str, base: str, head: str) -> str:
    return hashlib.sha256(textio.key_bytes(f"rco-suspects-shadow/v1:{mode}:{base}:{head}")).hexdigest()


def shadow_row(repo: Path, rep, skip_globs: list[str]) -> dict:
    from rco.ci.suspects.runner import _glob_re
    from rco.models import rco_suspects as M
    from rco.models.rco_suspects import features as F

    t0 = time.perf_counter()
    model = M.load_model()
    members = F.tree_members(repo, rep.head, [_glob_re(g) for g in skip_globs])
    scored = M.score_signals(model, F.sample_features(members))
    latency = (time.perf_counter() - t0) * 1000.0
    return {
        "input_hash": input_hash(rep.mode, rep.base, rep.head),
        "status_quo_decision": "flagged" if rep.findings else "clear",
        "classifier_pred": scored.pred,
        "confidence": round(scored.confidence, 6),
        "latency_ms": round(latency, 3),
    }


def log_path(repo: Path, given: str | None) -> Path:
    raw = given or os.environ.get(ENV_LOG) or None
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else Path.cwd() / p
    if (repo / ".rco").is_dir():
        return repo / DEFAULT_LOG
    from rco.store import facts
    return facts.default_path().parent / "shadow" / "rco_suspects.jsonl"


def record_shadow(repo: Path, rep, skip_globs: list[str], given_log: str | None) -> None:
    """Append one shadow row; never raises, never touches the report."""
    from rco.core import textio
    try:
        row = shadow_row(repo, rep, skip_globs)
        path = log_path(repo, given_log)
        path.parent.mkdir(parents=True, exist_ok=True)
        textio.Output.write_file(path, textio.json_text(row, sort_keys=True) + "\n", append=True)
    except Exception as e:  # shadow must never change the status-quo result
        textio.Output.stderr(f"rco suspects: shadow classifier skipped ({type(e).__name__}: {e}); "
                             "the rule-based report is unchanged")
