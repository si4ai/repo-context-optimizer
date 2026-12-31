"""Card 1353: identifier findings fail CI via the strict hygiene job in ci.yml.

Card 1487 (shared CI dedupe): every si4ai/.github call in every workflow
here uses one pin, SHARED_PIN.
"""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SHARED_PIN = "86c8d0199e066e45e4a4dea4524d9508fc7305a2"
# the shared release build and publish-pypi action (si4ai/.github main, #71):
# ci_gate fingerprint check, no test rerun at the tag
RELEASE_PIN = "00f4315618851028ddf4c5562ea800741abc630e"
HYGIENE = "si4ai/.github/.github/workflows/hygiene.yml@" + SHARED_PIN
_USES_RE = re.compile(r"uses:\s*si4ai/\.github/\S+@([0-9a-f]{40})")


def test_one_hygiene_job_is_strict_and_runs_the_rco_reports():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    calls = [name for name, job in jobs.items() if job.get("uses") == HYGIENE]
    # the shared scanner runs once per event, not once strict and once report-only
    assert calls == ["hygiene"]
    # strict: identifier findings fail the gate; rco_reports: the contract
    # reports run with this tree's rco
    assert jobs["hygiene"]["with"] == {"strict": True, "rco_reports": True}
    assert "hygiene" in jobs["ci_gate"]["needs"]


def test_every_shared_call_uses_one_pin():
    pins = {
        (path.name, pin)
        for path in sorted((ROOT / ".github/workflows").glob("*.yml"))
        for pin in _USES_RE.findall(path.read_text(encoding="utf-8"))
    }
    assert pins, "no si4ai/.github call found"
    release = {pin for name, pin in pins if name == "release.yml"}
    assert release == {SHARED_PIN, RELEASE_PIN}, sorted(pins)
    others = {pin for name, pin in pins if name != "release.yml"}
    assert others == {SHARED_PIN}, sorted(pins)
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    assert jobs["build"]["uses"] == "si4ai/.github/.github/workflows/release_build.yml@" + RELEASE_PIN
    assert "ci" not in jobs
    assert jobs["build"].get("with", {}).get("ci_check", "passed") == "passed"


def test_publish_waits_for_the_release_pass_gate():
    """no pypi publish without a validator pass at the tagged code (shared gate)."""
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    gate = jobs["pass_gate"]
    assert gate["uses"] == "si4ai/.github/.github/workflows/release_pass_gate.yml@" + SHARED_PIN
    assert gate["permissions"] == {"contents": "read", "statuses": "read"}
    assert "refs/tags/v" in gate["if"] and "'push'" in gate["if"]
    assert "pass_gate" in jobs["publish_pypi"]["needs"]
