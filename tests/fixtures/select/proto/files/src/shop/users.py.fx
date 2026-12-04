"""Greetings."""
from shop.v1 import user_pb2


def greet(user: user_pb2.User) -> str:
    return f"hi {user.name}"
