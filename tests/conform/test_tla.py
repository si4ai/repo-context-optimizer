"""TlaAdapter: strict 3-way TLC results, mutants, config resolution and fail-closed errors."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from rco.conform.results import Status
from rco.conform.spec import Check, ProtocolSpec
from rco.conform.tla import TlaAdapter, config_properties, find_jar, find_java, model_and_config

needs_tlc = pytest.mark.skipif(not (find_java() and find_jar()), reason="java and tla2tools.jar are needed")

TLA = """---- MODULE Counter ----
""" + "EXTENDS " + chr(78) + """aturals
VARIABLE x
Init == x = 0
Next == x' = IF x < 2 THEN x + 1 ELSE x
Spec == Init /\\ [][Next]_x
Below == x < %d
====
"""
CFG = "INIT Init\nNEXT Next\nINVARIANT Below\n"


def _suite(tmp_path: Path, bound: int = 3) -> Path:
    d = tmp_path / "suite"
    (d / "mutants").mkdir(parents=True)
    (d / "Counter.tla").write_text(TLA % bound, encoding="utf-8")
    (d / "Counter.cfg").write_text(CFG, encoding="utf-8")
    (d / "mutants" / "broken.cfg").write_text(CFG, encoding="utf-8")
    return d


def test_config_properties_and_model_resolution(tmp_path):
    assert sorted(config_properties("INVARIANT A\nINVARIANTS\n  B\n  C\nPROPERTY D\n")) == ["A", "B", "C", "D"]
    d = _suite(tmp_path)
    assert model_and_config(d / "Counter.tla") == (d / "Counter.tla", d / "Counter.cfg")
    assert model_and_config(d / "mutants" / "broken.cfg")[0] == d / "Counter.tla"
    spec = TlaAdapter().extract_spec(d / "Counter.tla")
    assert [c.id for c in spec.checks] == ["Below"]


@needs_tlc
def test_pass_counterexample_and_mutant(tmp_path):
    d = _suite(tmp_path)
    ok = TlaAdapter().run_checks(ProtocolSpec("c", checks=(Check("Below"),)), d / "Counter.tla")
    assert ok[0].status is Status.PASS and ok[0].ok and ok[0].exhaustive
    bad_dir = _suite(tmp_path / "bad", bound=2)
    bad = TlaAdapter().run_checks(ProtocolSpec("c", checks=(Check("Below"),)), bad_dir / "Counter.tla")
    assert bad[0].status is Status.COUNTEREXAMPLE and not bad[0].ok and "Below" in bad[0].detail
    mutant = TlaAdapter().run_checks(ProtocolSpec("c", checks=(Check("Below", "violation"),)),
                                     bad_dir / "mutants" / "broken.cfg")
    assert mutant[0].status is Status.COUNTEREXAMPLE and mutant[0].ok


@needs_tlc
def test_missing_config_and_parse_error_are_tool_errors(tmp_path):
    d = _suite(tmp_path)
    (d / "Counter.cfg").unlink()
    res = TlaAdapter().run_checks(ProtocolSpec("c"), d / "Counter.tla")
    assert res[0].status is Status.TOOL_ERROR and not res[0].ok
    d2 = _suite(tmp_path / "p")
    (d2 / "Counter.tla").write_text("---- MODULE Counter ----\nInit == (\n====\n", encoding="utf-8")
    res2 = TlaAdapter().run_checks(ProtocolSpec("c"), d2 / "Counter.tla")
    assert res2[0].status is Status.TOOL_ERROR and not res2[0].exhaustive


def test_missing_tools_fail_closed(tmp_path, monkeypatch):
    monkeypatch.delenv("RCO_JAVA", raising=False)
    monkeypatch.delenv("RCO_TLA2TOOLS", raising=False)
    monkeypatch.delenv("TLA2TOOLS", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    d = _suite(tmp_path)
    res = TlaAdapter().run_checks(ProtocolSpec("c", checks=(Check("Below"),)), d / "Counter.tla")
    assert res[0].status is Status.TOOL_ERROR and not res[0].ok
    assert os.environ["PATH"] == str(tmp_path)


@needs_tlc
def test_timeout_is_tool_error(tmp_path):
    d = _suite(tmp_path)
    res = TlaAdapter(timeout=0.001).run_checks(ProtocolSpec("c"), d / "Counter.tla")
    assert res[0].status is Status.TOOL_ERROR
