"""tools/contracts_matrix.py (card 1459): the contract parity table (docs/languages.md) is generated, never stale."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import contracts_matrix as cm  # noqa: E402


def test_readme_table_is_the_generated_one():
    assert cm.main(["--check"]) == 0


def test_a_stale_table_fails_the_check_and_a_rewrite_fixes_it(tmp_path):
    readme = tmp_path / "languages.md"
    fresh = (ROOT / "docs" / "languages.md").read_text(encoding="utf-8")
    row = cm.table().splitlines()[2]
    readme.write_text(fresh.replace(row, row.replace("|", "| stale", 1)), encoding="utf-8")
    assert cm.main(["--check", "--readme", str(readme)]) == 1
    assert cm.main(["--readme", str(readme)]) == 0
    assert readme.read_text(encoding="utf-8") == fresh


def test_every_language_has_one_row():
    rows = [ln for ln in cm.table().splitlines()[2:]]
    assert len(rows) == len(cm.CONTRACTS)
