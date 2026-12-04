import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shop.users import greet  # noqa: E402
from shop.v1 import user_pb2  # noqa: E402


def test_greet():
    assert greet(user_pb2.User(name="ada")) == "hi ada"
