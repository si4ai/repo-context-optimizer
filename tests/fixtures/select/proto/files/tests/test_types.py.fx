"""Type-checks a caller of shop.money against its stub with mypy."""
from pathlib import Path

from mypy import api

SRC = Path(__file__).resolve().parents[1] / "src"


def test_money_types(tmp_path, monkeypatch):
    monkeypatch.setenv("MYPYPATH", str(SRC))
    use = tmp_path / "use.py"
    use.write_text("from shop.money import add\n\nx: int = add(2, 3)\n")
    out, _err, code = api.run(["--no-incremental", "--cache-dir", str(tmp_path / "c"), str(use)])
    assert code == 0, out
