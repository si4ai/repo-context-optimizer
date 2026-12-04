from enum import Enum
from typing import Protocol, TypeAlias

class Color(Enum):
    RED = 1

class Sized(Protocol):
    def size(self) -> int: ...

Number: TypeAlias = int | float
