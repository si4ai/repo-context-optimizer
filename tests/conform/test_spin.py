"""SpinAdapter: fixed argv, strict 3-way results, mutants, fail-closed limits, cache."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from rco.conform import cache as cache_mod
from rco.conform.results import Status
from rco.conform.spec import Check, ProtocolSpec
from rco.conform.spin import SpinAdapter

needs_spin = pytest.mark.skipif(shutil.which("spin") is None or shutil.which("gcc") is None,
                                reason="spin and gcc are needed")

SAFE = "byte x = 0;\nactive proctype A() { x = 1 }\nactive proctype B() { x = 2 }\nltl p1 { [] (x != 3) }\n"
BAD = "byte x = 0;\nactive proctype A() { x = 3 }\nltl p1 { [] (x != 3) }\n"
LIVE_BAD = "byte x = 0;\nactive proctype A() { x = 1 }\nltl p2 { [] <> (x == 0) }\n"
ASSERT_BAD = "byte x = 0;\nactive proctype A() { x = 1; assert(x == 2) }\n"


def _model(tmp_path: Path, text: str, name: str = "m.pml") -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


@needs_spin
def test_pass_and_counterexample(tmp_path):
    ok = SpinAdapter().run_checks(ProtocolSpec("s", checks=(Check("p1"),)), _model(tmp_path, SAFE))
    assert ok[0].status is Status.PASS and ok[0].ok and ok[0].exhaustive
    bad = SpinAdapter().run_checks(ProtocolSpec("s", checks=(Check("p1"),)), _model(tmp_path, BAD, "b.pml"))
    assert bad[0].status is Status.COUNTEREXAMPLE and not bad[0].ok
    assert bad[0].finding().status is Status.COUNTEREXAMPLE


@needs_spin
def test_mutant_must_produce_the_expected_counterexample(tmp_path):
    mutant = SpinAdapter().run_checks(ProtocolSpec("m", checks=(Check("p1", "violation"),)),
                                      _model(tmp_path, BAD, "b.pml"))
    assert mutant[0].status is Status.COUNTEREXAMPLE and mutant[0].ok
    survived = SpinAdapter().run_checks(ProtocolSpec("m", checks=(Check("p1", "violation"),)),
                                        _model(tmp_path, SAFE))
    assert survived[0].status is Status.PASS and not survived[0].ok
    assert survived[0].finding() is not None


@needs_spin
def test_liveness_violation_is_caught(tmp_path):
    res = SpinAdapter().run_checks(ProtocolSpec("l", checks=(Check("p2"),)), _model(tmp_path, LIVE_BAD))
    assert res[0].status is Status.COUNTEREXAMPLE
    assert "liveness" in res[0].detail


@needs_spin
def test_assertion_model_uses_safety_search(tmp_path):
    res = SpinAdapter().run_checks(ProtocolSpec("a", checks=(Check("a1"),)), _model(tmp_path, ASSERT_BAD))
    assert res[0].status is Status.COUNTEREXAMPLE and "safety" in res[0].detail


@needs_spin
def test_depth_limit_fails_closed(tmp_path, monkeypatch):
    from rco.conform import spin
    monkeypatch.setattr(spin, "SEARCH_DEPTH", 2)
    res = SpinAdapter().run_checks(ProtocolSpec("s", checks=(Check("p1"),)), _model(tmp_path, SAFE))
    assert res[0].status is Status.TOOL_ERROR and not res[0].exhaustive
    assert "not exhaustive" in res[0].detail


def test_missing_spin_fails_closed(tmp_path):
    res = SpinAdapter(spin="/nonexistent/spin").run_checks(ProtocolSpec("s"), _model(tmp_path, SAFE))
    assert res[0].status is Status.TOOL_ERROR and not res[0].ok


@needs_spin
def test_missing_compiler_fails_closed(tmp_path):
    res = SpinAdapter(cc="/nonexistent/gcc").run_checks(ProtocolSpec("s"), _model(tmp_path, SAFE))
    assert res[0].status is Status.TOOL_ERROR


@needs_spin
def test_spin_syntax_error_is_tool_error(tmp_path):
    res = SpinAdapter().run_checks(ProtocolSpec("s"), _model(tmp_path, "this is not promela (((\n"))
    assert res[0].status is Status.TOOL_ERROR


@needs_spin
def test_capabilities_record_version_flags_depth_and_exhaustiveness(tmp_path):
    a = SpinAdapter(defines=("GUARD=2",))
    a.run_checks(ProtocolSpec("s", checks=(Check("p1"),)), _model(tmp_path, SAFE))
    cap = a.capabilities()
    assert cap.backend == "spin" and cap.verifier_version
    assert "-DGUARD=2" in cap.flags and cap.search_depth and cap.exhaustive


@needs_spin
def test_cache_reuses_results_by_model_version_and_flags(tmp_path):
    cache = cache_mod.ResultCache(tmp_path / "cache")
    model = _model(tmp_path, SAFE)
    first = SpinAdapter(cache=cache)
    first.run_checks(ProtocolSpec("s", checks=(Check("p1"),)), model)
    second = SpinAdapter(cache=cache)
    res = second.run_checks(ProtocolSpec("s", checks=(Check("p1"),)), model)
    assert first.runs == 1 and second.runs == 0 and second.hits == 1
    assert res[0].status is Status.PASS
    other = SpinAdapter(cache=cache, defines=("X=1",))
    other.run_checks(ProtocolSpec("s", checks=(Check("p1"),)), model)
    assert other.runs == 1


def test_tool_errors_are_not_cached(tmp_path):
    cache = cache_mod.ResultCache(tmp_path / "cache")
    cache.put("k", {"status": "tool_error"})
    assert cache.get("k") is None
    cache.put("k", {"status": "pass", "exhaustive": True})
    assert cache.get("k")["status"] == "pass"
    assert cache_mod.key(b"m", "6.5.1", ["-a"]) != cache_mod.key(b"m", "6.5.2", ["-a"])
    assert cache_mod.key(b"m", "6.5.1", ["-a"]) != cache_mod.key(b"n", "6.5.1", ["-a"])
