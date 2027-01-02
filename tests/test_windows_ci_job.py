"""Windows and macOS pytest jobs: the OS-selected tests on a fold into main and a v* tag, and they block."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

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
    # the merge-queue base ref is read by the shared ci-core.yml select job
    core = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]["core"]
    assert "ci-core.yml@" in core["uses"]


def test_pytest_windows_job_runs_os_selection_and_blocks_into_main():
    text = CI.read_text(encoding="utf-8")
    jobs = _jobs(text)
    # Windows runs in the shared ci-core.yml; no blocking OS job stays here,
    # and macOS and Linux ARM64 run off-peak in pytest-os.yml.
    assert "ci-core.yml@" in jobs["core"]
    for name in ("pytest_windows", "pytest_macos", "pytest_os", "select"):
        assert name not in jobs
    assert not (ROOT / ".github" / "workflows" / "macos-check.yml").exists()
    assert SHA.search(text)
    assert not FLOATING.search(text)
    # The plan carries the select flag; ci_gate needs the core caller.
    card = {"EVENT_NAME": "pull_request", "PR_BASE_REF": "release/0.2.2"}
    into_main = {"EVENT_NAME": "pull_request", "PR_BASE_REF": "main"}
    fold = dict(into_main, PR_HEAD_REF="release/0.3.7")
    assert "pytest_windows" not in plan({"pytest": "true", "pytest_windows": "false"}, card)
    # Windows runs on a fold into main and on a v* tag, not on other merges into main.
    assert "pytest_windows" not in plan({"pytest": "true", "pytest_windows": "true"}, into_main)
    assert "pytest_windows" not in plan({"pytest": "true"}, {"EVENT_NAME": "merge_group", "MQ_BASE_REF": "refs/heads/main"})
    tag = plan({"pytest": "true"}, {"EVENT_NAME": "push", "PUSH_REF": "refs/tags/v0.3.7"})
    assert "pytest_os" not in tag
    planned = plan({"pytest": "true", "pytest_windows": "true"}, fold)
    assert "pytest_os" not in planned
    # macOS runs off-peak; the shared pytest_windows job still blocks folds and tags.
    assert "pytest_windows" in planned
    assert "pytest_windows" in plan({}, fold)
    assert "pytest_windows" in tag
    assert "pytest_macos" not in planned
    assert "pytest_macos" not in tag
    assert "- core" in jobs["ci_gate"]
