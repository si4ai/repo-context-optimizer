"""Windows and macOS pytest jobs: the OS-selected tests on a fold into main and a v* tag, and they block."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.shared_gate import judge, plan  # noqa: E402
from ci.test_select import (  # noqa: E402
    KNOWN_JOBS,
    apply_event_jobs,
    targets_main,
    load_map,
    select_jobs,
)

CI = ROOT / ".github" / "workflows" / "ci.yml"
SELECT = ROOT / "ci" / "test-select.toml"
SHA = re.compile(r"actions/(checkout|setup-python)@[0-9a-f]{40}")
FLOATING = re.compile(r"actions/(checkout|setup-python)@v[0-9]")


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


def test_pytest_windows_runs_on_every_merge_into_main():
    assert "pytest_windows" in KNOWN_JOBS
    rules, jobs = load_map(SELECT)
    assert "pytest_windows" not in jobs
    # The path map still selects the ubuntu pytest job for the same files.
    assert select_jobs(["src/rco/cli.py"], rules) >= {"pytest"}
    assert "pytest_windows" not in select_jobs(["src/rco/cli.py"], rules)
    assert "pytest_windows" not in select_jobs(["tests/test_windows_ci_job.py"], rules)
    assert "pytest_windows" not in select_jobs(["ci/run_selected_tests.py"], rules)
    assert "pytest_windows" not in select_jobs([".gitattributes"], rules)
    assert "pytest_windows" not in select_jobs(["README.md", "CHANGELOG.md"], rules)
    into_main_pr = {
        "EVENT_NAME": "pull_request",
        "PR_BASE_REF": "main",
        "PR_HEAD_REF": "release/0.2.2",
    }
    assert targets_main(into_main_pr)
    assert "pytest_windows" in apply_event_jobs({"pytest"}, into_main_pr)
    # Head is not checked: a non-release branch into main also runs it.
    other_into_main = {
        "EVENT_NAME": "pull_request",
        "PR_BASE_REF": "main",
        "PR_HEAD_REF": "card/other",
    }
    assert targets_main(other_into_main)
    assert "pytest_windows" in apply_event_jobs({"pytest"}, other_into_main)
    card = {
        "EVENT_NAME": "pull_request",
        "PR_BASE_REF": "release/0.2.2",
        "PR_HEAD_REF": "card/windows",
    }
    assert not targets_main(card)
    assert "pytest_windows" not in apply_event_jobs({"pytest", "pytest_windows"}, card)
    release_queue = {
        "EVENT_NAME": "merge_group",
        "MQ_BASE_REF": "refs/heads/release/0.2.2",
    }
    assert not targets_main(release_queue)
    assert "pytest_windows" not in apply_event_jobs({"pytest", "pytest_windows"}, release_queue)
    main_queue = {
        "EVENT_NAME": "merge_group",
        "MQ_BASE_REF": "refs/heads/main",
    }
    assert targets_main(main_queue)
    assert "pytest_windows" in apply_event_jobs({"pytest"}, main_queue)
    assert "MQ_BASE_REF:" in (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_pytest_windows_job_runs_os_selection_and_blocks_into_main():
    text = CI.read_text(encoding="utf-8")
    jobs = _jobs(text)
    assert "pytest_windows" in jobs
    body = jobs["pytest_windows"]
    assert "runs-on: windows-latest" in body
    assert "continue-on-error" not in body
    assert "shell: bash" in body
    assert 'python-version: "3.12"' in body
    assert "Run the tests rco tests --os windows selects" in body
    assert "run: python ci/run_selected_tests.py --os windows" in body
    # never a bare pytest: an empty selection would make it run the whole suite
    assert "\n        run: pytest\n" not in body
    mac = jobs["pytest_macos"]
    assert "runs-on: macos-latest" in mac
    assert "continue-on-error" not in mac
    assert "run: python ci/run_selected_tests.py --os macos" in mac
    assert "\n        run: pytest\n" not in mac
    assert "needs: select" in body
    assert "contains(fromJSON(needs.select.outputs.plan || '[]'), 'pytest_windows')" in body
    assert "persist-credentials: false" in body
    assert SHA.search(body)
    assert not FLOATING.search(body)
    for action in ("checkout", "setup-python"):
        assert re.search(rf"actions/{action}@[0-9a-f]{{40}}", body)
    select = jobs["select"]
    assert "pytest_windows: ${{ steps.select.outputs.pytest_windows }}" in select
    assert "PR_BASE_REF:" in select
    assert "PR_HEAD_REF:" in select
    assert "MQ_BASE_REF:" in select
    # The plan carries the select flag; ci_gate needs pytest_windows.
    card = {"EVENT_NAME": "pull_request", "PR_BASE_REF": "release/0.2.2"}
    into_main = {"EVENT_NAME": "pull_request", "PR_BASE_REF": "main"}
    fold = dict(into_main, PR_HEAD_REF="release/0.3.7")
    assert "pytest_windows" not in plan({"pytest": "true", "pytest_windows": "false"}, card)
    # Windows runs on a fold into main and on a v* tag, not on other merges into main.
    assert "pytest_windows" not in plan({"pytest": "true", "pytest_windows": "true"}, into_main)
    assert "pytest_windows" not in plan({"pytest": "true"}, {"EVENT_NAME": "merge_group", "MQ_BASE_REF": "refs/heads/main"})
    assert "pytest_os" in plan({"pytest": "true"}, {"EVENT_NAME": "push", "PUSH_REF": "refs/tags/v0.3.7"})
    planned = plan({"pytest": "true", "pytest_windows": "true"}, fold)
    assert "pytest_os" in planned
    # Legacy pytest_windows / pytest_macos jobs are superseded by shared pytest_os.
    assert "pytest_windows" not in planned
    assert "pytest_macos" not in planned
    assert "- pytest_os" in jobs["ci_gate"]

    def needs(os_res):
        n = {"select": {"result": "success"}, "pytest": {"result": "success"}}
        n.update({j: {"result": "success"} for j in planned if j != "pytest_os"})
        if os_res:
            n["pytest_os"] = {"result": os_res}
        return n
    # On a fold into main, a red, skipped or missing pytest_os job fails the gate.
    assert judge(needs("success"), planned) == []
    assert "pytest_os is failure, expected success" in judge(needs("failure"), planned)
    assert "pytest_os is skipped, expected success" in judge(needs("skipped"), planned)
    assert judge(needs(None), planned)
    # Into a release branch a skipped pytest_os job is expected.
    rel = plan({"pytest": "true"}, card)
    n = {"select": {"result": "success"}, "pytest_os": {"result": "skipped"}}
    n.update({j: {"result": "success"} for j in rel})
    assert judge(n, rel) == []
