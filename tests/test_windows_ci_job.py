"""Card 1225: a path-selected windows-latest pytest job, not a required check."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ci.ci_gate import ADVISORY_JOBS, evaluate  # noqa: E402
from ci.test_select import KNOWN_JOBS, load_map, select_jobs  # noqa: E402

CI = ROOT / ".github" / "workflows" / "ci.yml"
SELECT = ROOT / "ci" / "test-select.toml"
SHA = re.compile(r"actions/(checkout|setup-python|upload-artifact)@[0-9a-f]{40}")
FLOATING = re.compile(r"actions/(checkout|setup-python|upload-artifact)@v[0-9]")


def _jobs(text: str) -> dict[str, str]:
    """Return top-level job blocks from the workflow jobs mapping."""
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line == "jobs:")
    except StopIteration:
        return {}
    found: dict[str, str] = {}
    name = None
    buf: list[str] = []
    for line in lines[start + 1:]:
        m = re.match(r"^  ([A-Za-z0-9_]+):\s*$", line)
        if m:
            if name is not None:
                found[name] = "\n".join(buf) + "\n"
            name = m.group(1)
            buf = [line]
            continue
        if name is not None:
            buf.append(line)
    if name is not None:
        found[name] = "\n".join(buf) + "\n"
    return found


def test_pytest_windows_is_path_selected_and_known():
    assert "pytest_windows" in KNOWN_JOBS
    rules, jobs = load_map(SELECT)
    assert "pytest_windows" in jobs
    # The windows job verifies the same files as the ubuntu pytest job.
    assert select_jobs(["src/rco/cli.py"], rules) >= {"pytest", "pytest_windows"}
    assert select_jobs(["tests/test_windows_ci_job.py"], rules) >= {"pytest", "pytest_windows"}
    assert select_jobs(["ci/run_selected_tests.py"], rules) >= {"pytest", "pytest_windows"}
    assert select_jobs([".gitattributes"], rules) == {"pytest", "pytest_windows"}
    assert "pytest_windows" not in select_jobs(["README.md", "CHANGELOG.md"], rules)


def test_pytest_windows_job_is_advisory_windows_runner():
    text = CI.read_text(encoding="utf-8")
    jobs = _jobs(text)
    assert "pytest_windows" in jobs
    body = jobs["pytest_windows"]
    assert "runs-on: windows-latest" in body
    assert "continue-on-error: true" in body
    assert "shell: bash" in body
    assert "python-version: \"3.12\"" in body
    assert "python ci/run_selected_tests.py --from-env" in body
    assert "needs: select" in body
    assert "needs.select.outputs.pytest_windows == 'true'" in body
    assert "persist-credentials: false" in body
    assert SHA.search(body)
    assert not FLOATING.search(body)
    for action in ("checkout", "setup-python", "upload-artifact"):
        assert re.search(rf"actions/{action}@[0-9a-f]{{40}}", body)
    # The select job exposes the path-map output this job waits on.
    select = jobs["select"]
    assert "pytest_windows: ${{ steps.select.outputs.pytest_windows }}" in select
    # Not a required check: ci_gate ignores a red run.
    assert "pytest_windows" in ADVISORY_JOBS
    ok, bad, _ = evaluate(
        [
            {"name": "pytest", "conclusion": "success"},
            {"name": "pytest_windows", "conclusion": "failure"},
        ]
    )
    assert ok and bad == []
