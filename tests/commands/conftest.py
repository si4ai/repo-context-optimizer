"""A two-commit scratch repo for the command tests, and a runner that reads --out."""

import pytest

from rco import cli
from rco.core import fixture
from rco.core.output import emit


@pytest.fixture
def repo(tmp_path):
    root, base = fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "",
        "pkg/a.py": "def run() -> int:\n    return 1\n",
        "pkg/b.py": "from pkg.a import run\n\n\ndef main() -> int:\n    return run()\n",
        "tests/test_b.py": "from pkg.b import main\n\n\ndef test_main():\n    assert main() == 1\n",
    })
    head = fixture.commit(root, {"pkg/a.py": "def run(x: int = 0) -> int:\n    return x\n"})
    return root, base, head


@pytest.fixture
def via_cli(tmp_path):
    """Run `rco ARGS --format json --out F`; return (exit code, bytes of F)."""
    def go(*args: str) -> tuple[int, bytes]:
        out = tmp_path / "cli.json"
        code = cli.main([*args, "--format", "json", "--out", str(out)])
        return code, out.read_bytes() if out.exists() else b""
    return go


@pytest.fixture
def direct(tmp_path):
    """Emit a report the way a command does; return (exit code, bytes)."""
    def go(report) -> tuple[int, bytes]:
        out = tmp_path / "direct.json"
        code = emit(report, "json", out)
        return int(code), out.read_bytes()
    return go
