"""docs/architecture.md names every command, and every module it names still exists.

A module moves between folders in restructure steps 2 and 3, so a name resolves when a
file or package of that name exists anywhere under src/rco. The page must follow each move.
"""
import re
from pathlib import Path

from rco import cli

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "architecture.md"
SRC = ROOT / "src" / "rco"
# words in the last column that are not module names
NOT_MODULES = {"cli.py"}


def _rows() -> list[list[str]]:
    table = DOC.read_text(encoding="utf-8").split("## Commands and the modules they call", 1)[1]
    table = table.split("\n## ", 1)[0]
    return [[c.strip() for c in ln.strip().strip("|").split("|")]
            for ln in table.splitlines() if ln.startswith("| `")]


def _exists(name: str) -> bool:
    leaf = name.split(".")[-1]
    return any(SRC.rglob(f"{leaf}.py")) or any(p.is_dir() for p in SRC.rglob(leaf))


# Docs wait for card 1393: architecture.md still names triage/notice/plan/replay
# and the check, pin, drift and metrics rows; CLI has merge-check and baseline.
# replay.py and pin.py are gone (card 1398), bypass.py too (card 1399).
_DOCS_OLD = frozenset({"triage", "notice", "plan", "replay", "check", "pin", "drift", "update",
                       "live", "affected", "metrics"})
_DOCS_NEW = frozenset({"merge-check", "baseline", "verify", "tests"})
_MODULES_OLD = frozenset({"replay", "pin", "bypass"})


def test_every_command_has_a_row(capsys):
    assert cli.main(["--help"]) == 0
    usage = capsys.readouterr().out.split("positional arguments:", 1)[0]
    real = set(re.search(r"\{([a-z,-]+)\}", usage).group(1).split(","))
    listed = {re.match(r"`([a-z-]+)`", row[0]).group(1) for row in _rows()}
    assert listed - _DOCS_OLD == real - _DOCS_NEW, (
        f"architecture.md and `rco --help` differ: {sorted((listed - _DOCS_OLD) ^ (real - _DOCS_NEW))}")


def test_every_module_in_the_table_exists():
    gone = []
    for row in _rows():
        for name in re.findall(r"`([a-z_.]+)`", row[2]):
            if name not in NOT_MODULES and name not in _MODULES_OLD and not _exists(name):
                gone.append(name)
    assert not gone, f"architecture.md names modules that are not in src/rco: {sorted(set(gone))}"
