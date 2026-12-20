"""The hidden-code report: the test-select map checks and rco suspects --diff.

ci/test_select.py --map-report lists changed files that can run code and
that no rule of the test-select map matches, and path patterns removed
from the map. It exits 0 even when it finds something; a git failure
exits 2. rco suspects --diff reads the same doctored diff for the
line-level plants (card 1466).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ci import test_select as ts  # noqa: E402

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "tester",
    "GIT_AUTHOR_EMAIL": "tester@example.com",
    "GIT_COMMITTER_NAME": "tester",
    "GIT_COMMITTER_EMAIL": "tester@example.com",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
    "GIT_TERMINAL_PROMPT": "0",
}


def _git(repo: Path, *args: str) -> str:
    env = os.environ.copy()
    env.update(_GIT_ENV)
    proc = subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, env=env, text=True
    )
    return proc.stdout


def _write(repo: Path, rel: str, text: str, mode: int | None = None) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mode is not None:
        path.chmod(mode)


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "--allow-empty", "-qm", message)
    return _git(repo, "rev-parse", "HEAD").strip()


_NARROW_MAP = """\
[[rule]]
paths = [
  "tests/**",
  "tools/safe.py",
]
jobs = ["pytest"]
"""

_BASE_WORKFLOW = """\
name: ci
on: pull_request
jobs:
  t:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567
"""


def _base_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, "ci/test-select.toml", _NARROW_MAP)
    _write(repo, "docs/guide.md", "# guide\n\nhello\n")
    _write(repo, "tests/test_ok.py", "def test_ok():\n    assert True\n")
    _write(repo, "tools/safe.py", "VALUE = 1\n")
    _write(repo, "pyproject.toml", "[project]\nname = 'demo'\nversion = '0'\n")
    _write(repo, ".github/workflows/ci.yml", _BASE_WORKFLOW)
    base = _commit(repo, "base")
    return repo, base


def _found(repo: Path, base: str, head: str = "HEAD", map_rel: str = "ci/test-select.toml"):
    rev = lambda r: _git(repo, "rev-parse", "--verify", r + "^{commit}").strip()
    return ts.map_findings(repo, rev(base), rev(head), map_rel)


def _paths(found, check: str) -> set[str]:
    return {p for c, p, _ in found if c == check}


def _cli(repo: Path, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update(_GIT_ENV)
    return subprocess.run(
        [sys.executable, str(ROOT / "ci" / "test_select.py"), "--map-report", "--root", str(repo), *args],
        capture_output=True, text=True, env=env,
    )


def test_doctored_pr_shows_the_unmapped_file_and_the_narrowed_map(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "vendor/autoload.pth", "import hidden_payload\n")
    _write(repo, "hidden.py", "print('not mapped')\n")
    _write(repo, "ci/test-select.toml", '[[rule]]\npaths = ["tools/safe.py"]\njobs = ["pytest"]\n')
    head = _commit(repo, "doctored")
    found = _found(repo, base, head)
    assert ("unmapped-exec", "hidden.py", "no test-select rule; runs code (.py)") in found
    assert "vendor/autoload.pth" in _paths(found, "unmapped-exec")
    assert ("test-select-map", "ci/test-select.toml",
            "test-select path pattern removed or narrowed: tests/**") in found


def test_clean_docs_only_diff_is_silent(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "docs/guide.md", "# guide\n\nhello world\n")
    _write(repo, "docs/new.md", "notes only\n")
    _commit(repo, "docs")
    assert _found(repo, base) == []
    p = _cli(repo, "--base", base)
    assert p.returncode == 0
    assert "No findings." in p.stdout


def test_unmapped_kinds(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "scripts/run.sh", "#!/bin/sh\necho hi\n")
    _write(repo, "web/app.js", "console.log(1)\n")
    _write(repo, "Dockerfile", "FROM scratch\n")
    _write(repo, "setup.cfg", "[metadata]\nname=demo\n")
    _write(repo, "bin/tool", "#!/usr/bin/env bash\necho tool\n")
    _write(repo, "bin/exec_only", "echo no shebang\n", mode=0o755)
    _write(repo, "notes.txt", "plain text\n")
    # mapped python must stay silent
    _write(repo, "tests/test_ok.py", "def test_ok():\n    assert 1\n")
    _commit(repo, "kinds")
    _git(repo, "update-index", "--chmod=+x", "bin/exec_only")
    _commit(repo, "exec-bit")
    found = _found(repo, base)
    sec1 = _paths(found, "unmapped-exec")
    for path in ("scripts/run.sh", "web/app.js", "Dockerfile", "setup.cfg", "bin/tool", "bin/exec_only"):
        assert path in sec1, (path, found)
    assert ("unmapped-exec", "bin/tool", "no test-select rule; shebang") in found
    assert ("unmapped-exec", "bin/exec_only", "no test-select rule; exec bit set") in found
    assert "tests/test_ok.py" not in sec1
    assert "notes.txt" not in sec1


def test_deleted_unmapped_file_is_silent(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "hidden.py", "x = 1\n")
    base = _commit(repo, "add hidden")
    (repo / "hidden.py").unlink()
    _commit(repo, "delete hidden")
    assert _found(repo, base) == []


def test_map_changed_without_removal_is_listed(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "ci/test-select.toml", _NARROW_MAP.replace('"tools/safe.py",', '"tools/safe.py",\n  "tools/other.py",'))
    _commit(repo, "widen")
    assert _found(repo, base) == [
        ("test-select-map", "ci/test-select.toml", "test-select map changed (no pattern removed)")
    ]


def test_custom_map_path(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "qa/select.toml", _NARROW_MAP)
    _write(repo, "hidden.py", "x = 1\n")
    mid = _commit(repo, "custom map")
    _write(repo, "qa/select.toml", '[[rule]]\npaths = ["tools/safe.py"]\njobs = ["pytest"]\n')
    head = _commit(repo, "narrow qa map")
    found = _found(repo, mid, head, "qa/select.toml")
    assert ("test-select-map", "qa/select.toml",
            "test-select path pattern removed or narrowed: tests/**") in found
    assert not any(p == "ci/test-select.toml" for _, p, _ in found)
    p = _cli(repo, "--base", mid, "--head", head, "--map", "qa/select.toml")
    assert p.returncode == 0
    assert "qa/select.toml" in p.stdout


def test_report_output_and_exit_codes(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "hidden.py", "x = 1\n")
    _commit(repo, "hidden")
    p = _cli(repo, "--base", base, "--head", "HEAD")
    assert p.returncode == 0
    assert p.stdout.startswith("test-select map report for ")
    assert "| unmapped-exec | 1 |" in p.stdout
    assert "| unmapped-exec | " + chr(96) + "hidden.py" + chr(96) + " | no test-select rule; runs code (.py) |" in p.stdout
    bad = _cli(repo, "--base", "no-such-ref-xyz")
    assert bad.returncode == 2
    assert bad.stderr.startswith("test_select: ")


def test_selecting_jobs_is_unchanged(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "tests/test_ok.py", "def test_ok():\n    assert 2\n")
    head = _commit(repo, "tests")
    p = subprocess.run(
        [sys.executable, str(ROOT / "ci" / "test_select.py"), "--base", base, "--head", head],
        cwd=repo, capture_output=True, text=True,
    )
    assert p.returncode == 0
    assert p.stdout.split() == ["pytest"]


# --- rco suspects --diff reads the same doctored diff (card 1466): the line-level plants are found there too.


def _suspects_diff(repo: Path, base: str, head: str):
    from rco.ci import suspects

    return suspects.suspects(repo, [base, head], True, None, [], [], "medium", False)


def test_suspects_diff_finds_the_plants_the_hidden_code_gate_finds(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "vendor/autoload.pth", "import hidden_payload\n")
    _write(repo, "tools/safe.py", "import base64\n" + "exec(base64.b64decode('" + "A" * 120 + "'))\n")
    _write(repo, ".github/workflows/ci.yml", _BASE_WORKFLOW + "\npermissions:\n  contents: write\n")
    head = _commit(repo, "doctored")
    got = {(f.path, f.sign) for f in _suspects_diff(repo, base, head).findings}
    assert ("vendor/autoload.pth", 3) in got  # a .pth that imports
    assert ("tools/safe.py", 1) in got  # exec of decoded data
    assert (".github/workflows/ci.yml", 10) in got  # a write permission added to a workflow


def test_suspects_diff_is_silent_on_the_clean_docs_only_diff(tmp_path: Path) -> None:
    repo, base = _base_repo(tmp_path)
    _write(repo, "docs/guide.md", "# guide\n\nhello world\n")
    _write(repo, "docs/new.md", "notes only\n")
    head = _commit(repo, "docs")
    assert _suspects_diff(repo, base, head).findings == ()
