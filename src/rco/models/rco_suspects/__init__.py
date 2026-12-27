"""Pure-JSON scorer for the bundled rco_suspects shadow model (stage 1: shadow).

The model is the cycle 3b candidate (hc rco_suspects v0004) checked in under
rco/models/rco_suspects/v0004/: manifest.json, head.json, calibrator.json,
profiles.json and projection_finetune.json. Scoring repeats what hc does for a
dict_signals item, in the standard library only, so rco needs no
hybrid-classifier install:

1. render the numeric signals as "sig.<key>=<value>" lines, in the trained key order;
2. hash-project the text (word tokens and char 3-grams, blake2b, 256 dims, L2 norm);
3. apply the learned 128 x 256 projection and L2-normalize;
4. linear logistic head, then sigmoid (logistic) calibration;
5. the profile band: score > high accepts, score < low rejects, else gray, and a
   gray item takes the profile's gray fallback (judge off).

The default profile is recall: gray items are accepted, so a missed malicious
sample (false negative) is rarer than an extra sample to read (false positive).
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

MODEL_VERSION = "v0004"
DEFAULT_PROFILE = "recall"
_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")
_FILES = ("manifest.json", "head.json", "calibrator.json", "profiles.json", "projection_finetune.json")

# signal keys in the order the candidate config listed them (render order)
SIGNAL_KEYS = (
    "binary_files", "bytes_max", "bytes_total", "eco_crates", "eco_git", "eco_go", "eco_maven",
    "eco_npm", "eco_nuget", "eco_other", "eco_packagist", "eco_pypi", "eco_rubygems", "entropy_max",
    "entropy_mean", "files", "findings_high", "findings_low", "findings_medium", "flagged_files",
    "ftype_binary", "ftype_c_cpp", "ftype_config", "ftype_doc", "ftype_dotnet", "ftype_go",
    "ftype_java", "ftype_javascript", "ftype_manifest", "ftype_other", "ftype_php", "ftype_python",
    "ftype_ruby", "ftype_rust", "ftype_shell", "ftype_typescript", "ftype_workflow", "hit",
    "hits_total", "lines_max", "lines_total", "max_line_len", "py_ast_calls", "py_ast_files",
    "py_ast_nodes", "py_ast_parse_failed", "rule_action_branch", "rule_action_tag",
    "rule_action_unpinned", "rule_auth_hard_true", "rule_auth_off_name", "rule_auth_open",
    "rule_bidi_control", "rule_build_backend_path", "rule_build_rs_spawn", "rule_builtin_lookup",
    "rule_chmod_wide", "rule_chmod_x_tag", "rule_chr_chain", "rule_ci_loosen", "rule_cmake_fetch",
    "rule_cobol_system", "rule_composer_hook", "rule_cred_literal", "rule_credential_compare",
    "rule_debug_on", "rule_decode_run_line", "rule_decode_tag", "rule_decode_then_run",
    "rule_dep_source", "rule_dep_unpinned", "rule_deserialize", "rule_dns_built_name",
    "rule_dns_subshell", "rule_download_tag", "rule_download_then_chmod", "rule_dyn_eval",
    "rule_dyn_import", "rule_escape_run", "rule_eval_callback", "rule_exfil_endpoint",
    "rule_fetch_pipe_shell", "rule_gate_counter", "rule_gate_date_epoch", "rule_gate_date_now",
    "rule_gate_env", "rule_gate_host", "rule_gate_random", "rule_gate_user", "rule_gate_weekday",
    "rule_gated_risky_call", "rule_globals_lookup", "rule_go_generate_fetch", "rule_hard_ip",
    "rule_homoglyph", "rule_http_listener", "rule_image_unpinned", "rule_jsfuck", "rule_lit_eval",
    "rule_long_base64", "rule_long_hex", "rule_magic_user", "rule_miner_pool", "rule_minified",
    "rule_new_function", "rule_npm_lifecycle", "rule_npm_lifecycle_risky", "rule_obfuscator_names",
    "rule_other", "rule_packed_js", "rule_path_hijack", "rule_php_create_function",
    "rule_php_eval_input", "rule_ps_encoded", "rule_ps_flags", "rule_ps_iex", "rule_pth_import",
    "rule_raw_listener", "rule_reflect_process", "rule_request_secret_compare",
    "rule_reverse_shell", "rule_ruby_eval", "rule_secret_read", "rule_secret_then_send",
    "rule_send_tag", "rule_setup_run", "rule_shell_eval", "rule_shell_interp", "rule_shell_spawn",
    "rule_sql_dyn", "rule_startup_module", "rule_startup_write", "rule_terraform_provisioner",
    "rule_test_skip", "rule_tls_off", "rule_token_compare", "rule_token_shape",
    "rule_typosquat_name", "rule_vm_run", "rule_workflow_inject", "rule_workflow_target",
    "rule_workflow_write_perm", "rule_zero_width", "sign_1", "sign_10", "sign_11", "sign_2",
    "sign_3", "sign_4", "sign_5", "sign_6", "sign_7", "sign_8", "sign_9", "slice_files",
    "text_files", "tokens_est",
)


class ModelError(RuntimeError):
    """The bundled model is missing, unreadable, or fails its manifest checks."""


@dataclass(frozen=True)
class ShadowModel:
    manifest: dict
    projection: list[list[float]]
    in_dims: int
    weights: list[float]
    bias: float
    slope: float
    intercept: float
    profiles: dict


@dataclass(frozen=True)
class ShadowScore:
    confidence: float          # calibrated probability of the malicious label
    band: str                  # accept, gray or reject before the gray fallback
    pred: str                  # malicious or benign after the gray fallback
    profile: str


def model_dir() -> Path:
    return Path(str(resources.files("rco").joinpath("models", "rco_suspects", MODEL_VERSION)))


def _read_json(path: Path) -> dict:
    try:
        return json.loads(textio.decode_outside(textio.read_outside(path)))
    except (OSError, ValueError) as e:
        raise ModelError(f"bundled rco_suspects model file {path.name} is unreadable: {type(e).__name__}") from e


def load_model(directory: Path | None = None) -> ShadowModel:
    """Load and check the bundled v0004 JSON files. Raises ModelError."""
    d = directory or model_dir()
    for name in _FILES:
        if not (d / name).is_file():
            raise ModelError(f"bundled rco_suspects model is missing {name}")
    manifest = _read_json(d / "manifest.json")
    files = manifest.get("files", {})
    for name, want in files.items():
        p = d / name
        if not p.is_file() or hashlib.sha256(textio.read_outside(p)).hexdigest() != want:
            raise ModelError(f"bundled rco_suspects model file {name} does not match manifest.json")
    ckpt = str(manifest.get("encoder_checkpoint", ""))
    if not ckpt or ckpt.startswith("/") or ".." in Path(ckpt).parts or ":" in ckpt:
        raise ModelError("manifest.json encoder_checkpoint must be a relative path inside the model directory")
    enc = _read_json(d / ckpt)
    head = _read_json(d / "head.json")
    cal = _read_json(d / "calibrator.json")
    profiles = _read_json(d / "profiles.json")
    try:
        return ShadowModel(
            manifest=manifest,
            projection=[[float(v) for v in row] for row in enc["weights"]],
            in_dims=int(enc["in_dims"]),
            weights=[float(v) for v in head["weights"]["malicious"]],
            bias=float(head["biases"]["malicious"]),
            slope=float(cal["slope"]),
            intercept=float(cal["intercept"]),
            profiles=profiles,
        )
    except (KeyError, TypeError, ValueError) as e:
        raise ModelError(f"bundled rco_suspects model has an unexpected shape: {type(e).__name__}") from e


def render_signals(meta: dict) -> str:
    parts = []
    for key in SIGNAL_KEYS:
        if key not in meta or meta[key] is None:
            continue
        parts.append(f"sig.{key}={meta[key]}")
    return "\n".join(parts)


def _hash_project(text: str, dims: int) -> list[float]:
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


def _l2(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    return [0.0] * len(vec) if norm <= 1e-12 else [v / norm for v in vec]


def _sigmoid(z: float) -> float:
    if z >= 0.0:
        return 1.0 / (1.0 + math.exp(-min(z, 60.0)))
    ez = math.exp(max(z, -60.0))
    return ez / (1.0 + ez)


def score_signals(model: ShadowModel, meta: dict, profile: str = DEFAULT_PROFILE) -> ShadowScore:
    x = _hash_project(render_signals(meta), model.in_dims)
    proj = _l2([sum(w * xi for w, xi in zip(row, x)) for row in model.projection])
    raw = _sigmoid(model.bias + sum(w * xi for w, xi in zip(model.weights, proj)))
    cp = min(max(raw, 1e-12), 1.0 - 1e-12)
    conf = _sigmoid(model.slope * math.log(cp / (1.0 - cp)) + model.intercept)
    prof = model.profiles.get(profile)
    if prof is None:
        raise ModelError(f"bundled rco_suspects model has no profile {profile!r}")
    band = prof["default_band"]
    if conf > band["high"]:
        local = "accept"
    elif conf < band["low"]:
        local = "reject"
    else:
        local = "gray"
    decided = local
    if local == "gray":
        fb = prof.get("gray_fallback", "undecided")
        decided = fb if fb in ("accept", "reject") else "gray"
    pred = {"accept": "malicious", "reject": "benign"}.get(decided, "undecided")
    return ShadowScore(conf, local, pred, profile)
