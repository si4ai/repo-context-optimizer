"""Windows and macOS run on release folds and v* tags (PR #429).

Each test pins one gate-plan or workflow fact that a mutation survived
review without: pytest_windows back in into_main, pytest_windows dropped
from the tag list, pytest_macos planned again, a si4ai/.github checkout
ref reverted, and the Dependabot pip group removed.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
GATE = tomllib.loads((ROOT / "ci" / "gate.toml").read_text(encoding="utf-8"))
# macOS and Linux ARM64 run off-peak in pytest-os.yml, outside ci_gate
OS_JOBS = {"pytest_os"}
DROPPED_JOBS = {"pytest_macos"}
SHARED_PIN = "e5426707b395539b8ff8d7dfde1b31bff4077995"


def test_os_jobs_are_not_planned_on_every_merge_into_main():
    assert not OS_JOBS & set(GATE["into_main"])
    assert not OS_JOBS & set(GATE["fold"]["jobs"])
    assert GATE["fold"]["base"] == "main"
    assert GATE["fold"]["head_prefix"] == "release/"


def test_os_jobs_are_planned_on_v_tags():
    assert not OS_JOBS & set(GATE["tag"])
    daily = (ROOT / ".github" / "workflows" / "pytest-os.yml").read_text(encoding="utf-8")
    assert "daily_os_check: true" in daily
    assert not (ROOT / ".github" / "workflows" / "macos-check.yml").exists()


def test_pytest_windows_is_required_on_folds_and_tags():
    assert "pytest_windows" in GATE["fold"]["jobs"]
    assert "pytest_windows" in GATE["tag"]
    # The fold and tag plans are the only places that require Windows tests.
    others = [GATE.get(k, []) for k in ("always", "flagged", "into_main", "into_release")]
    others += list(GATE.get("event_jobs", {}).values())
    for jobs in others:
        assert "pytest_windows" not in jobs


def test_dropped_os_jobs_are_not_planned_anywhere():
    lists = [GATE.get(k, []) for k in ("always", "flagged", "into_main", "tag")]
    lists += [v for v in GATE.get("event_jobs", {}).values()]
    lists.append(GATE["fold"]["jobs"])
    for jobs in lists:
        assert not DROPPED_JOBS & set(jobs)


def _shared_pins() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        lines = path.read_text(encoding="utf-8").splitlines()
        pins: set[str] = set()
        for i, line in enumerate(lines):
            m = re.search(r"uses:\s*si4ai/\.github/\S+@([0-9a-f]{40})", line)
            if m:
                pins.add(m.group(1))
            if line.strip() == "repository: si4ai/.github":
                for follow in lines[i + 1 : i + 4]:
                    m = re.match(r"\s*ref:\s*([0-9a-f]{40})\s*$", follow)
                    if m:
                        pins.add(m.group(1))
                        break
        if pins:
            found[path.name] = pins
    return found


def test_every_shared_checkout_and_call_uses_the_synced_pin():
    found = _shared_pins()
    assert "ci.yml" in found
    refs = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert refs.count("repository: si4ai/.github") >= 1
    wrong = {name: sorted(pins) for name, pins in found.items() if pins != {SHARED_PIN}}
    assert not wrong, wrong


def test_dependabot_groups_pip_and_actions_updates():
    cfg = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    groups = {u["package-ecosystem"]: u.get("groups") for u in cfg["updates"]}
    assert groups["pip"] == {"pip": {"patterns": ["*"]}}
    assert groups["github-actions"] == {"actions": {"patterns": ["*"]}}


def test_shared_ci_runs_only_supported_python_versions():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["requires-python"] == ">=3.12"
    core = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]["core"]
    assert core["with"]["python_version"] == "3.12"
    assert json.loads(core["with"]["python_versions"]) == ["3.12", "3.13"]
    assert GATE["python_matrix"] == ["pytest_py313"]
    # The shared jobs need the test extra (PyYAML), and hidden_code always runs.
    extra = core["with"]["install_extra"]
    assert extra in project["project"]["optional-dependencies"]
    assert extra == "test"
    assert "hidden_code" in GATE["always"]
