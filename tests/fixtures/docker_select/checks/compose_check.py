from pathlib import Path


def test_the_database_is_postgres_16():
    assert "image: postgres:16" in Path("compose.yaml").read_text()
