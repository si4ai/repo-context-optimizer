"""Card 1353: identifier findings fail CI via the strict hygiene job in ci.yml.

Card 1487 (shared CI dedupe): every si4ai/.github call in every workflow
here uses one pin, SHARED_PIN.
"""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SHARED_PIN = "92291b00d9532fd0103084151b1715ae77e0f0ca"
HYGIENE = "si4ai/.github/.github/workflows/hygiene.yml@" + SHARED_PIN
_USES_RE = re.compile(r"uses:\s*si4ai/\.github/\S+@([0-9a-f]{40})")


def test_hygiene_job_is_strict_and_hygiene_report_stays_report_only():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    assert jobs["hygiene"]["uses"] == HYGIENE
    assert jobs["hygiene"]["with"] == {"strict": True}
    assert jobs["hygiene_report"]["uses"] == HYGIENE
    # the report call also runs the rco contract reports with this tree's rco
    assert jobs["hygiene_report"]["with"] == {"rco_reports": True}


def test_every_shared_call_uses_one_pin():
    pins = {
        (path.name, pin)
        for path in sorted((ROOT / ".github/workflows").glob("*.yml"))
        for pin in _USES_RE.findall(path.read_text(encoding="utf-8"))
    }
    assert pins, "no si4ai/.github call found"
    assert {pin for _name, pin in pins} == {SHARED_PIN}, sorted(pins)


def test_publish_waits_for_the_release_pass_gate():
    """no pypi publish without a validator pass at the tagged code (shared gate)."""
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    gate = jobs["pass_gate"]
    assert gate["uses"] == "si4ai/.github/.github/workflows/release_pass_gate.yml@" + SHARED_PIN
    assert gate["permissions"] == {"contents": "read", "statuses": "read"}
    assert "refs/tags/v" in gate["if"] and "'push'" in gate["if"]
    assert "pass_gate" in jobs["publish_pypi"]["needs"]
