from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_port_matches_app():
    from app.main import PORT
    assert f'"{PORT}:{PORT}"' in (ROOT / "compose.yaml").read_text()
