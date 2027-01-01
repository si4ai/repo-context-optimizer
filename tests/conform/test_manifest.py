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


def test_schema_parses_protocols_transitions_and_pairing():
    m = mf.loads(GOOD)
    p = m.protocol("publish")
    assert p is not None and p.mode == "enforced" and p.backend == "spin"
    assert p.spec.transition("cas").target == "new"
    assert p.spec.edges() == frozenset({("old", "publish", "new")})
    assert p.fault_pairing == ("tests/test_cas.py", "tests/test_crash.py")
    assert p.bypass_allowlist[0].reason == "read only"
    assert m.protocol("other").mode == "shadow"


@pytest.mark.parametrize("bad, needle", [
    ('[protocol.p]\ncommand = "make check"\n', "declarative"),
    ('[protocol.p]\nrun = "pytest"\n', "declarative"),
    ('[protocol.p]\nshell = "x"\n', "declarative"),
    ('[protocol.p]\neval = "x"\n', "declarative"),
    ('[protocol.p]\nmodel = "a.pml; rm -rf x"\n', "shell syntax"),
    ('[protocol.p]\nmodel = "$(id).pml"\n', "shell syntax"),
    ('[protocol.p]\ninvariants = ["python -c 1"]\n', "command string"),
    ('[protocol.p]\nunknown_key = 1\n', "unknown key"),
    ('[protocol.p]\nmode = "loose"\n', "mode"),
    ('[protocol.p]\nmode = "enforced"\n', "backend and model"),
    ('[protocol.p]\nmodel = "../outside.pml"\n', "inside the repo"),
    ('[protocol.p]\nmodel = "/etc/passwd"\n', "inside the repo"),
    ('[protocol.p]\nbypass_allowlist = [{ path = "a.py" }]\n', "reason"),
    ('[protocol.p]\nchecks = [{ id = "c", expect = "maybe" }]\n', "expect"),
    ('version = 2\n', "version"),
    ('[protocol.p]\ntransitions = [{ id = "a", from = "x", to = "y", operation = "o" }, { id = "a", from = "x", to = "y", operation = "o" }]\n', "duplicate"),
])
def test_schema_rejects_unsafe_or_invalid_manifests(bad, needle):
    with pytest.raises(mf.ManifestError) as e:
        mf.loads(bad)
    assert needle in str(e.value)


