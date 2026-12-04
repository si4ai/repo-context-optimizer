"""A store of items."""
LIMIT = 3


class Store:
    """Holds items."""

    name: str = ""

    def get(self, key: str) -> str:
        """Get one item."""
        return key


def open_store() -> Store:
    """Open a store."""
    return Store()
