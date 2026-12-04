"""The tool command line."""
import argparse

from .store import open_store


def main(argv=None):
    """Run the tool."""
    p = argparse.ArgumentParser(prog="tool")
    p.add_argument("--dry-run", action="store_true")
    p.parse_args(argv)
    return open_store().get("k")
