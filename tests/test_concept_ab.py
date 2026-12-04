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
