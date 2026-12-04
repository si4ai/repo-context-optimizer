"""Type shapes."""
from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple, Protocol, TypeAlias


class Color(Enum):
    """A color."""

    RED = 1
    GREEN = 2


class Sized(Protocol):
    """Has a size."""

    def size(self) -> int: ...


@dataclass
class Point:
    """A point."""

    x: int
    y: int


class Pair(NamedTuple):
    first: int


Number: TypeAlias = int | float
