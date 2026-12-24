"""Shared synthetic repository for the doc-sync tests (card 1611)."""
from __future__ import annotations

import pytest

from rco.core import fixture

SYNTH_FILES = {
    "README.md": (
        b"# tool\n\n"
        b"Run `tool run --dry-run` using `pkg/core/api.py` (`pkg.core.api`).\n\n"
        b"Stale CLI: `tool purge` and `tool run --bogus`.\n"
        b"Stale paths: `pkg/gone.py` and `pkg.missing`.\n\n"
        b"```sh\n"
        b"# example output from another repo should not flag dead paths\n"
        b"pkg/example_only/fake.py\n"
        b"```\n"
    ),
    "docs/guide.md": (
        b"# Guide\n\n"
        b"The `pkg/core` module exposes `fetch_item`.\n"
        b"Old doc ref: `docs/deleted.md`.\n"
    ),
    "pkg/__init__.py": b"",
    "pkg/core/__init__.py": b"",
    "pkg/core/api.py": (
        b"\"\"\"Core API.\"\"\"\n"
        b"import argparse\n\n"
        b"def fetch_item(item_id: int) -> str:\n"
        b"    return str(item_id)\n\n"
        b"def _helper() -> None:\n"
        b"    pass\n\n"
        b"def make_parser():\n"
        b"    p = argparse.ArgumentParser(prog='tool')\n"
        b"    sub = p.add_subparsers(dest='cmd')\n"
        b"    run = sub.add_parser('run', help='run it')\n"
        b"    run.add_argument('--dry-run', action='store_true', help='preview')\n"
        b"    run.add_argument('--hidden', action='store_true', help='undocumented flag')\n"
        b"    sub.add_parser('secret', help='undocumented subcommand')\n"
        b"    return p\n"
    ),
    "pkg/internal/__init__.py": b"",
    "pkg/internal/worker.py": (
        b"\"\"\"Undocumented subsystem.\"\"\"\n"
        b"import argparse\n\n"
        b"def run_worker() -> int:\n"
        b"    return 0\n\n"
        b"def main():\n"
        b"    p = argparse.ArgumentParser(prog='worker.py')\n"
        b"    p.add_argument('--once', action='store_true')\n"
        b"    return p\n"
    ),
    "tests/test_api.py": b"def test_ok():\n    assert True\n",
}


def make_synth(tmp_path):
    root, sha = fixture.make_repo(tmp_path / "repo", SYNTH_FILES)
    return root, sha


def synth(tmp_path):
    return make_synth(tmp_path)


@pytest.fixture
def synth(tmp_path):
    return make_synth(tmp_path)
