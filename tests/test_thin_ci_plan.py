"""Windows and macOS run on release folds and v* tags (PR #429).

Each test pins one gate-plan or workflow fact that a mutation survived
review without: pytest_windows back in into_main, pytest_windows dropped
from the tag list, pytest_macos planned again, a si4ai/.github checkout
ref reverted, and the Dependabot pip group removed.
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
GATE = tomllib.loads((ROOT / "ci" / "gate.toml").read_text(encoding="utf-8"))
OS_JOBS = {"pytest_os"}
DROPPED_JOBS = {"pytest_windows", "pytest_macos"}
SHARED_PIN = "86c8d0199e066e45e4a4dea4524d9508fc7305a2"
# the shared release build and publish-pypi action (si4ai/.github main, #71):
# ci_gate fingerprint check, no test rerun at the tag
RELEASE_PIN = "00f4315618851028ddf4c5562ea800741abc630e"


def test_os_jobs_are_not_planned_on_every_merge_into_main():
    assert not OS_JOBS & set(GATE["into_main"])
    assert OS_JOBS <= set(GATE["fold"]["jobs"])
    assert GATE["fold"]["base"] == "main"
    assert GATE["fold"]["head_prefix"] == "release/"


def test_os_jobs_are_planned_on_v_tags():
    assert OS_JOBS <= set(GATE["tag"])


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
    wrong = {}
    for name, pins in found.items():
        expected = {SHARED_PIN, RELEASE_PIN} if name == "release.yml" else {SHARED_PIN}
        if pins != expected:
            wrong[name] = sorted(pins)
    assert not wrong, wrong


def test_dependabot_groups_pip_and_actions_updates():
    cfg = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    groups = {u["package-ecosystem"]: u.get("groups") for u in cfg["updates"]}
    assert groups["pip"] == {"pip": {"patterns": ["*"]}}
    assert groups["github-actions"] == {"actions": {"patterns": ["*"]}}
