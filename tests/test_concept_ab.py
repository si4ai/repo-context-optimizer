"""tools/concept_ab.py: one-change-at-a-time A/B on a train-only val split."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import concept_ab as ab  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "baseline" / "concepts"
SRC = ROOT / "src"


def test_val_repos_are_deterministic():
    train = [
        "aiohttp", "attrs", "click", "flask", "gin", "httpx", "jinja",
        "pip", "pytest", "redis-py", "rich", "scrapy", "sqlmodel", "tox",
        "werkzeug",
    ]
    assert ab.val_repo_ids(train) == ["gin", "redis-py", "werkzeug"]
    # order of the input does not matter
    assert ab.val_repo_ids(list(reversed(train))) == ["gin", "redis-py", "werkzeug"]


def test_rare_cutoff_is_at_most_five_inner_positives():
    inner = [
        {"concepts": ["rare.one"]},
        {"concepts": ["rare.one", "common.a"]},
        {"concepts": ["common.a"] * 1},
    ]
    # inflate common.a to 6 items
    items = [{"concepts": ["common.a"]} for _ in range(6)]
    items.append({"concepts": ["rare.one"]})
    items.append({"concepts": ["rare.one"]})
    rare, common, pos = ab.rare_common(items)
    assert pos["rare.one"] == 2
    assert pos["common.a"] == 6
    assert "rare.one" in rare and "common.a" in common
    assert ab.RARE_MAX_TRAIN_POS == 5


def test_inv_freq_weights_are_inverse_to_positive_count():
    ys = [1, 0, 0, 0, 0, 0, 0, 0, 0, 0]  # 1 of 10
    wp, wn = ab.example_weights(ys, ab.WEIGHT_INV_FREQ)
    assert wp == 10.0 and wn == 1.0
    bp, bn = ab.example_weights(ys, ab.WEIGHT_BALANCED)
    assert bp == 10.0 / 2.0 and bn == 10.0 / (2.0 * 9)


def test_keep_rule_requires_a_strict_micro_or_macro_win():
    best = {"micro_f1": 0.5, "macro_f1": 0.4}
    assert ab.beats({"micro_f1": 0.51, "macro_f1": 0.3}, best) is True
    assert ab.beats({"micro_f1": 0.5, "macro_f1": 0.41}, best) is True
    assert ab.beats({"micro_f1": 0.5, "macro_f1": 0.4}, best) is False
    assert ab.beats({"micro_f1": 0.49, "macro_f1": 0.9}, best) is False


def test_hybrid_choice_ties_go_to_names():
    gold = {("r", "file", "a"): {"x", "y"}}
    # model and names both get x right; names misses y, model misses y too (tie on y)
    model = {("r", "file", "a"): {"x": 1.0, "y": 0.0}}
    names = {("r", "file", "a"): {"x": 1.0, "y": 0.0}}
    choice = ab.hybrid_choice(gold, model, 0.5, names, 0.3, ["x", "y"])
    assert choice["x"] == "names"
    assert choice["y"] == "names"
    # model strictly better on y
    model = {("r", "file", "a"): {"x": 1.0, "y": 1.0}}
    choice = ab.hybrid_choice(gold, model, 0.5, names, 0.3, ["x", "y"])
    assert choice["y"] == "model"


def test_hybrid_defaults_an_unknown_concept_to_names():
    keys = [("r", "file", "a")]
    model = {keys[0]: {"x": 1.0}}
    names = {keys[0]: {"x": 0.0, "z": 1.0}}
    choice = {"x": "model"}
    out = ab.apply_hybrid(model, 0.5, names, 0.3, choice, keys, concept_ids=["x", "z"])
    assert out[keys[0]]["x"] == 1.0
    assert out[keys[0]]["z"] == 1.0  # default names, 1.0 >= 0.3


def test_committed_ab_run_matches_the_docs_table():
    run = json.loads((DATA / "model-tfidf-lr-ab-run.json").read_text(encoding="utf-8"))
    assert run["val_repos"] == ["gin", "redis-py", "werkzeug"]
    assert run["n_inner"] == 240 and run["n_val"] == 67
    assert run["rare_max_train_pos"] == 5
    assert run["n_rare"] == 16 and run["n_common"] == 33
    assert run["best_arm"] == "A3"
    assert run["drops_applied"] is False
    by = {a["arm"]: a for a in run["arms"]}
    assert by["A0"]["kept"] is True
    assert by["A1"]["kept"] is False and by["A2"]["kept"] is False
    assert by["A3"]["kept"] is True
    assert by["A0"]["val"]["micro_f1"] == 0.331
    assert by["A0"]["val"]["macro_f1"] == 0.12
    assert by["A1"]["val"]["micro_f1"] == 0.331
    assert by["A2"]["val"]["micro_f1"] == 0.164
    assert by["A3"]["val"]["micro_f1"] == 0.613
    assert by["A3"]["val"]["macro_f1"] == 0.517
    assert by["A3"]["val"]["rare_micro_f1"] == 0.571
    assert by["A3"]["val"]["common_micro_f1"] == 0.609
    assert by["A3"]["n_choice_model"] == 3
    assert by["A3"]["n_choice_names"] == 49
    fin = run["final"]
    assert fin["arm"] == "A3" and fin["hybrid"] is True
    assert fin["heldout"]["heldout_structured"]["micro"]["f1"] == 0.579
    assert fin["heldout"]["heldout_flat"]["micro"]["f1"] == 0.508
    assert fin["heldout"]["heldout_structured"]["beats_names_micro"] is False
    assert fin["heldout"]["heldout_flat"]["beats_names_micro"] is True
    text = (DATA.parent / "concepts.md").read_text(encoding="utf-8")
    assert "| A3 (+ model-or-names hybrid) | 0.613 | 0.517 | 0.571 | 0.609 |" in text
    assert "0.579" in text and "0.508" in text


def test_ab_trainer_is_not_part_of_the_runtime_package():
    hits = []
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "concept_ab" in text or "model-tfidf-lr-ab" in text:
            hits.append(str(path.relative_to(ROOT)))
    assert hits == []
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "sklearn" not in pyproject and "scikit-learn" not in pyproject


def test_ab_check_matches_committed_accuracy():
    # about one minute; locks val and held-out numbers, not wall-clock times
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "concept_ab.py"), "check", "--dir", str(DATA)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert out["ok"] is True
    assert out["errors"] == []


def test_soft_gate_respects_min_sup_and_ties_go_to_names():
    gold = {
        ("r1", "file", "a"): {"x", "rare"},
        ("r1", "file", "b"): {"x"},
        ("r2", "file", "c"): set(),
    }
    names = {
        ("r1", "file", "a"): {"x": 0.9, "rare": 0.0},
        ("r1", "file", "b"): {"x": 0.1, "rare": 0.0},
        ("r2", "file", "c"): {"x": 0.0, "rare": 0.0},
    }
    model = {
        ("r1", "file", "a"): {"x": 0.9, "rare": 0.95},
        ("r1", "file", "b"): {"x": 0.85, "rare": 0.05},
        ("r2", "file", "c"): {"x": 0.05, "rare": 0.05},
    }
    alphas = ab.soft_gate_fit(gold, model, 0.5, names, 0.3, ["x", "rare"], min_sup=2)
    # rare has only 1 positive (< min_sup=2), so it stays at 0.0 (names)
    assert alphas["rare"] == 0.0
    # x rescues item b while keeping a true and c false
    assert alphas["x"] > 0.0
    applied = ab.soft_gate_apply(alphas, model, 0.5, names, 0.3, list(gold.keys()), ["x", "rare"])
    assert applied[("r1", "file", "a")]["x"] >= 0.5
    assert applied[("r1", "file", "b")]["x"] >= 0.5
    assert applied[("r2", "file", "c")]["x"] < 0.5


def test_or_union_keeps_names_and_adds_high_confidence_model_hits():
    gold = {
        ("r1", "file", "a"): {"x"},
        ("r1", "file", "b"): {"x"},
        ("r2", "file", "c"): set(),
    }
    names = {
        ("r1", "file", "a"): {"x": 0.8},
        ("r1", "file", "b"): {"x": 0.0},
        ("r2", "file", "c"): {"x": 0.0},
    }
    model = {
        ("r1", "file", "a"): {"x": 0.1},
        ("r1", "file", "b"): {"x": 0.85},
        ("r2", "file", "c"): {"x": 0.2},
    }
    add_th = ab.or_union_fit(gold, model, names, 0.3, ["x"], min_sup=2, min_gain=0.02)
    assert add_th["x"] is not None and add_th["x"] >= 0.8
    out = ab.or_union_apply(add_th, model, names, 0.3, list(gold.keys()), ["x"])
    assert out[("r1", "file", "a")]["x"] == 1.0
    assert out[("r1", "file", "b")]["x"] == 1.0
    assert out[("r2", "file", "c")]["x"] == 0.0


def test_repo_bootstrap_ci_deterministic_and_directional():
    gold = {
        ("r1", "file", "a"): {"x"},
        ("r2", "file", "b"): {"x"},
        ("r3", "file", "c"): {"x"},
    }
    base = {k: {"x": 0.0} for k in gold}
    arm = {k: {"x": 1.0} for k in gold}
    same = ab.repo_bootstrap_ci(gold, base, 0.5, base, 0.5, ["x"], n_boot=200, seed=7)
    assert same == {"diff": 0.0, "lo": 0.0, "hi": 0.0}
    better = ab.repo_bootstrap_ci(gold, arm, 0.5, base, 0.5, ["x"], n_boot=200, seed=7)
    assert better["diff"] == 1.0 and better["lo"] == 1.0 and better["hi"] == 1.0


def test_score_hybrid_cli_markdown_default_and_json(tmp_path):
    # Using ab-names-scores.json itself as model scores verifies end-to-end frozen eval
    names_file = DATA / "ab-names-scores.json"
    md = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "concept_ab.py"),
            "score-hybrid",
            "--dir",
            str(DATA),
            "--model-scores",
            str(names_file),
            "--model-threshold",
            "0.3",
            "--n-boot",
            "100",
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert md.returncode == 0, md.stderr
    assert "| split | hybrid micro | hybrid macro | names micro | names macro | 95% ci vs names |" in md.stdout
    assert "| heldout_structured |" in md.stdout

    js = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "concept_ab.py"),
            "score-hybrid",
            "--dir",
            str(DATA),
            "--model-scores",
            str(names_file),
            "--model-threshold",
            "0.3",
            "--n-boot",
            "100",
            "--format",
            "json",
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert js.returncode == 0, js.stderr
    rep = json.loads(js.stdout)
    assert rep["mode"] == "soft-gate"
    assert rep["splits"]["heldout_structured"]["micro_f1"] == rep["splits"]["heldout_structured"]["names_micro_f1"]


def _score_hybrid(*extra, mode="soft-gate"):
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / "concept_ab.py"), "score-hybrid", "--dir", str(DATA),
         "--model-scores", str(DATA / "ab-names-scores.json"), "--n-boot", "50", "--format", "json",
         "--mode", mode, *extra],
        cwd=ROOT, check=False, capture_output=True, text=True,
    )


def test_score_hybrid_applies_per_class_threshold_overrides():
    plain = json.loads(_score_hybrid().stdout)
    high = json.loads(_score_hybrid("--class-threshold", "arch.mvc=0.99").stdout)
    low = json.loads(_score_hybrid("--class-threshold", "arch.mvc=0.01").stdout)
    assert high["filter_config"]["overrides"] == {"arch.mvc": 0.99}
    # raising one concept's threshold drops its weaker hits; lowering it keeps more
    base = plain["splits"]["val"]["names_micro_f1"]
    assert high["splits"]["val"]["names_micro_f1"] != base or low["splits"]["val"]["names_micro_f1"] != base
    assert high["splits"]["val"]["names_micro_f1"] != low["splits"]["val"]["names_micro_f1"]


def test_per_class_threshold_changes_only_that_concept():
    key = ("r", "file", "a.py")
    names = {key: {"c.one": 0.6, "c.two": 0.6}}
    out = ab.or_union_apply({}, {}, names, 0.3, [key], ["c.one", "c.two"], class_thresholds={"c.one": 0.9})
    assert out[key] == {"c.one": 0.0, "c.two": 1.0}
    plain = ab.or_union_apply({}, {}, names, 0.3, [key], ["c.one", "c.two"])
    assert plain[key] == {"c.one": 1.0, "c.two": 1.0}
    shifted = ab.shift_scores_for_classes(names, 0.3, {"c.one": 0.9})
    assert shifted[key]["c.one"] < 0.3 <= shifted[key]["c.two"]


def test_score_hybrid_bad_filter_values_exit_2_without_traceback():
    for bad in (["--class-threshold", "bad"], ["--class-threshold", "a=2"], ["--threshold", "1.5"],
                ["--repo", "/nonexistent/rco-043-missing"]):
        proc = _score_hybrid(*bad)
        assert proc.returncode == 2, (bad, proc.returncode, proc.stderr)
        assert "traceback" not in proc.stderr.lower(), proc.stderr
        assert "error:" in proc.stderr
