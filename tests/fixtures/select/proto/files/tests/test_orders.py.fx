import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shop.orders import total_of  # noqa: E402
from shop.v1 import common_pb2, order_pb2  # noqa: E402


def test_total():
    o = order_pb2.Order(id="1", lines=[common_pb2.Money(cents=2), common_pb2.Money(cents=3)])
    assert total_of(o) == 5
