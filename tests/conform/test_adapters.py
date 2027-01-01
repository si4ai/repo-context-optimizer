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


def test_backend_and_code_interfaces_are_narrow_protocols():
    class Spin:
        def capabilities(self):
            return BackendCapability("spin")

        def extract_spec(self, model):
            return ProtocolSpec("p")

        def run_checks(self, spec, model):
            return [CheckResult(spec.name, "c", Status.PASS)]

        def export_traces(self, spec, model):
            return None

    class Py:
        language = "python"

        def anchors(self, path):
            return []

        def state_writes(self, path, stores):
            return []

        def fingerprint(self, path):
            return ""

    assert isinstance(Spin(), ModelBackendAdapter)
    assert isinstance(Py(), CodeAdapter)
    assert not isinstance(object(), ModelBackendAdapter)
    reg = BackendRegistry()
    reg.register("spin", Spin())
    assert reg.get("spin") is not None and reg.get("tlc") is None
    assert BACKENDS.get("spin") is None  # foundation ships no backend


