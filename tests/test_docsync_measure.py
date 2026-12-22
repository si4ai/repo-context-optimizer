"""Card 1499: the doc-sync measurement doc keeps its coverage shares consistent with their counts."""
import re
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs" / "measure" / "docsync-vs-grep.md"
ROW = re.compile(r"\| ([\d,]+) / ([\d,]+) \| ([\d.]+)% \|$")


def _rows(text: str) -> list[tuple[int, int, float]]:
    out = []
    for line in text.splitlines():
        m = ROW.search(line)
        if m:
            out.append((int(m[1].replace(",", "")), int(m[2].replace(",", "")), float(m[3])))
    return out


def test_every_no_exact_link_share_matches_its_counts():
    rows = _rows(DOC.read_text(encoding="utf-8"))
    assert len(rows) >= 30
    for linked, total, share in rows:
        assert linked <= total
        assert abs(100 * (total - linked) / total - share) < 0.06, (linked, total, share)


def test_scenario_7_records_no_verdict_without_cold_runs():
    text = DOC.read_text(encoding="utf-8")
    assert "No verdict yet." in text
    assert text.count("| not run | not run | not run |") == 4
