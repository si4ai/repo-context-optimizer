from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_base_image():
    assert (ROOT / "Dockerfile").read_text().splitlines()[0] == "FROM python:3.12-slim"
