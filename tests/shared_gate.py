"""The shared si4ai/.github tools/gate_plan.py, bound to this repo's ci/gate.toml.

ci.yml runs the shared planner and judge at the workflow pin. Tests load
it from .si4ai-github/tools (clone si4ai/.github there at the pin in
.github/workflows/ci.yml); without it they skip. The planner's own tests
live in si4ai/.github, run against a copy of this repo's gate config.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / ".si4ai-github" / "tools" / "gate_plan.py"


def _mod():
    if not SHARED.is_file():
        pytest.skip("si4ai/.github tools not checked out at .si4ai-github; see tests/shared_gate.py")
    spec = importlib.util.spec_from_file_location("shared_gate_plan", SHARED)
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.path.insert(0, str(SHARED.parent))
    spec.loader.exec_module(mod)
    return mod


def plan(flags, env):
    mod = _mod()
    return mod.plan(flags, env, mod.load_config(ROOT))


def judge(needs, planned):
    return _mod().judge(needs, planned)
