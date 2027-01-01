"""rco conform command wiring; manifest, results and CLI checks are in tests/conform/test_conform.py."""
from rco import cli


def test_conform_is_routed_and_described():
    assert "conform" in cli.ROUTES
    assert cli.ROUTES["conform"].name == "conform"
