"""Order totals."""
from shop.v1 import order_pb2


def total_of(order: order_pb2.Order) -> int:
    return sum(m.cents for m in order.lines)
