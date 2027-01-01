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


def test_trace_schema_accepts_metadata_and_rejects_payloads():
    line = json.dumps({"protocol": "publish", "entity": "m0", "op": "publish",
                       "before": "old", "after": "new", "reason": "cas_ok"})
    assert traces.parse_traces(line + "\n")[0]["op"] == "publish"
    with pytest.raises(traces.TraceError):
        traces.parse_traces("")
    with pytest.raises(traces.TraceError):
        traces.parse_trace_line(json.dumps({"protocol": "p", "entity": "e", "op": "o",
                                            "before": "a", "after": "b", "payload": "secret"}))
    with pytest.raises(traces.TraceError):
        traces.parse_trace_line(json.dumps({"protocol": "p", "entity": "e", "op": "o",
                                            "before": "a b c", "after": "b"}))


