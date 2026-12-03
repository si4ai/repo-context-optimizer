from pathlib import Path


def test_the_image_serves_on_8000():
    assert "EXPOSE 8000" in Path("deploy/app.Dockerfile").read_text()
