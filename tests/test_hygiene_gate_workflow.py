"""Card 1353: identifier findings fail CI via the strict hygiene job in ci.yml."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
GATE_PIN = ("si4ai/.github/.github/workflows/hygiene.yml@"
            "62bfc74fbc4e782b1dd36671dc943fa30a16edfe")
CI_PIN = ("si4ai/.github/.github/workflows/hygiene.yml@"
          "23c056780f193d140e042491ac81a59cafb71a14")


def test_hygiene_job_is_strict_and_hygiene_report_stays_report_only():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    assert jobs["hygiene"]["uses"] == GATE_PIN
    assert jobs["hygiene"]["with"] == {"strict": True}
    assert jobs["hygiene_report"]["uses"] == CI_PIN
    assert "with" not in jobs["hygiene_report"]
