"""ci_gate judge for the path-filtered protocol job (card 1633).

ci.yml ci_gate runs this instead of calling the shared judge directly:

    python3 ci/protocol_gate.py

The shared judge (si4ai/.github tools/gate_plan.py, checked out at the
workflow pin under .si4ai-github/tools) is red unless every planned job
is success and every job not in the plan is skipped. protocol_select is
planned on every event (ci/gate.toml always). protocol_conformance runs
only when protocol_select outputs run=true, so this wrapper adds
protocol_conformance to the plan only in that case, then runs the shared
judge unchanged:

- protocol_select run=false and protocol_conformance skipped: green.
- protocol_select run=true and protocol_conformance success: green.
- protocol_conformance failure or cancellation: red.
- protocol_conformance skipped while selected, or run while not
  selected: red.
- protocol_select not success: red (the shared judge sees it).

ci.yml ci_gate of the thin caller runs `python3 ci/protocol_gate.py
--caller`: the same plan adjustment, then the shared `judge --caller`,
which checks core_ok and only the custom jobs in ci_gate.needs.

Reads NEEDS and PLAN as the shared judge does. Exit 2 when NEEDS is not
JSON or the shared judge is missing.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PROTOCOL_JOB = "protocol_conformance"
SELECT_JOB = "protocol_select"
SHARED_JUDGE = Path(".si4ai-github") / "tools" / "gate_plan.py"


def selected(needs: dict) -> bool:
    """protocol_select reported that a protocol path changed."""
    info = needs.get(SELECT_JOB) or {}
    outputs = info.get("outputs") or {}
    return str(outputs.get("run", "")).strip().lower() == "true"


def plan_with_protocol(raw_plan: str, needs: dict) -> str:
    """PLAN with protocol_conformance added when protocol_select selected it.

    An empty or invalid PLAN is passed through, so the shared judge still
    reports a missing plan.
    """
    if not raw_plan or not selected(needs):
        return raw_plan
    try:
        planned = json.loads(raw_plan)
    except ValueError:
        return raw_plan
    if not isinstance(planned, list):
        return raw_plan
    if PROTOCOL_JOB not in planned:
        planned = [*planned, PROTOCOL_JOB]
    return json.dumps(planned, separators=(",", ":"))


def main() -> int:
    args = sys.argv[1:]
    if args not in ([], ["--caller"]):
        print("usage: protocol_gate.py [--caller]", file=sys.stderr)
        return 2

    raw_needs = os.environ.get("NEEDS") or "{}"
    try:
        needs = json.loads(raw_needs)
    except ValueError:
        print("protocol_gate: NEEDS is not JSON", file=sys.stderr)
        return 2
    if not isinstance(needs, dict):
        print("protocol_gate: NEEDS is not a JSON object", file=sys.stderr)
        return 2
    if not SHARED_JUDGE.is_file():
        print("protocol_gate: shared judge missing at %s" % SHARED_JUDGE, file=sys.stderr)
        return 2
    env = dict(os.environ)
    env["PLAN"] = plan_with_protocol(os.environ.get("PLAN") or "", needs)
    print("protocol_select run:", "true" if selected(needs) else "false")
    cmd = [sys.executable, str(SHARED_JUDGE), "judge"]
    if args == ["--caller"]:
        cmd.append("--caller")
    return subprocess.run(cmd, env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
