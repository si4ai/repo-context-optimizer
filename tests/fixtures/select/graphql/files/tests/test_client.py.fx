import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app import user_fields  # noqa: E402


def test_user_has_name():
    assert "name" in user_fields()
