"""--max-tokens and rco.toml [output] max_tokens: compact path:line fallback."""
import json
import os
import subprocess
import sys
from pathlib import Path

from rco.core import fixture

FILES = {
    "pkg/__init__.py": '"""Pkg."""\n',
    "pkg/a.py": "def alpha(x: int) -> int:\n    return beta(x)\n",
    "pkg/b.py": "def beta(x: int) -> int:\n    return x + 1\n",
    "pkg/c.py": "def gamma(x: int) -> int:\n    return alpha(x)\n",
}


def _repo(tmp_path: Path) -> Path:
    repo, _sha = fixture.make_repo(tmp_path / "r", FILES)
    return repo


def _run(repo: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    e = os.environ.copy()
    e["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    e["RCO_CONCEPTS_CLASSIFIER_MODE"] = "off"
    if env:
        e.update(env)
    return subprocess.run([sys.executable, "-m", "rco", *args, "--repo", str(repo)],
                          capture_output=True, env=e, cwd=repo)


def test_under_ceiling_is_unchanged(tmp_path):
    repo = _repo(tmp_path)
    base = _run(repo, "map", "--for", "pkg/a.py")
    capped = _run(repo, "map", "--for", "pkg/a.py", "--max-tokens", "100000")
    assert base.returncode == 0 and capped.returncode == 0
    assert capped.stdout == base.stdout


def test_over_ceiling_markdown_is_path_line_pointers(tmp_path):
    repo = _repo(tmp_path)
    base = _run(repo, "map", "--for", "pkg/a.py")
    got = _run(repo, "map", "--for", "pkg/a.py", "--max-tokens", "40")
    assert got.returncode == 0
    assert got.stdout != base.stdout
    text = got.stdout.decode()
    assert "truncated" in text
    assert "pkg/" in text and ":" in text
    assert len(got.stdout) < len(base.stdout)


def test_over_ceiling_json_is_compact_object(tmp_path):
    repo = _repo(tmp_path)
    got = _run(repo, "map", "--search", "alpha|beta|gamma", "--max-tokens", "30")
    assert got.returncode == 0
    obj = json.loads(got.stdout)
    assert obj["truncated"] is True
    assert obj["max_tokens"] == 30
    assert obj["pointers"]
    assert all(":" in p for p in obj["pointers"])


def test_toml_default_and_zero_override(tmp_path):
    repo = _repo(tmp_path)
    (repo / "rco.toml").write_text("[output]\nmax_tokens = 40\n")
    base = _run(repo, "map", "--for", "pkg/a.py", "--max-tokens", "0")
    capped = _run(repo, "map", "--for", "pkg/a.py")
    assert b"truncated" in capped.stdout
    assert b"truncated" not in base.stdout
    cli = _run(repo, "map", "--for", "pkg/a.py", "--max-tokens", "100000")
    assert cli.stdout == base.stdout


def test_diff_fallback_keeps_exit_code(tmp_path):
    repo = _repo(tmp_path)
    fixture.commit(repo, {"pkg/b.py": "def beta(x: int) -> str:\n    return str(x)\n"})
    base = _run(repo, "diff", "HEAD~1", "HEAD")
    got = _run(repo, "diff", "HEAD~1", "HEAD", "--max-tokens", "20")
    assert got.returncode == base.returncode
    assert b"truncated" in got.stdout or b"pointers" in got.stdout


def test_negative_max_tokens_is_usage(tmp_path):
    repo = _repo(tmp_path)
    got = _run(repo, "map", "--max-tokens", "-1")
    assert got.returncode == 2


def test_help_documents_max_tokens():
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    for cmd in ("map", "diff"):
        p = subprocess.run([sys.executable, "-m", "rco", cmd, "--help"], capture_output=True, env=env)
        assert p.returncode == 0
        assert b"--max-tokens" in p.stdout
