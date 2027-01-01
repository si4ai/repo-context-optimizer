"""rco conform foundation: manifest schema, no-exec rejection, 3-way results, CLI."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from rco import cli
from rco.conform import manifest as mf, traces, weaken
from rco.conform.adapters import BACKENDS, BackendRegistry, BackendCapability, CodeAdapter, ModelBackendAdapter
from rco.conform.results import CheckResult, Status
from rco.conform.spec import ProtocolSpec
from rco.core.output import Exit

GOOD = '''
version = 1

[protocol.publish]
mode = "enforced"
backend = "spin"
model = "verify/model.pml"
code = ["src/update.py"]
state_stores = ["pointer"]
invariants = ["monotonic"]
tests = ["tests/test_update.py"]
concurrency_tests = ["tests/test_cas.py"]
fault_tests = ["tests/test_crash.py"]
fingerprint = "abc"
states = ["old", "new"]

[[protocol.publish.transitions]]
id = "cas"
from = "old"
to = "new"
operation = "publish"
anchors = ["src/update.py:publish"]

[[protocol.publish.checks]]
id = "p1"
expect = "pass"

[[protocol.publish.bypass_allowlist]]
path = "src/legacy.py"
reason = "read only"

[protocol.other]
mode = "shadow"
'''


def test_three_way_result_types_are_strict():
    assert [s.value for s in Status] == ["pass", "counterexample", "tool_error"]
    assert Status.parse("pass") is Status.PASS
    assert Status.parse("counterexample") is Status.COUNTEREXAMPLE
    for bogus in ("ok", "PASS", True, None, ""):
        assert Status.parse(bogus) is Status.TOOL_ERROR
    assert CheckResult("p", "c", Status.PASS).ok
    assert not CheckResult("p", "c", Status.PASS, exhaustive=False).ok
    assert CheckResult("p", "c", Status.PASS, exhaustive=False).finding().status is Status.TOOL_ERROR
    assert CheckResult("p", "c", Status.COUNTEREXAMPLE).finding().status is Status.COUNTEREXAMPLE


