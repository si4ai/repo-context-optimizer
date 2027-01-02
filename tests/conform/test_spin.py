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


TWO_CLAIMS = (
    "byte x = 0;\n"
    "active proctype A() { x = 1 }\n"
    "ltl gl1 { [] (x != 3) }\n"
    "ltl gl2 { [] (x != 1) }\n"
)

FAIR_MODEL = (
    "byte x = 0;\n"
    "active proctype A() { do :: x == 0 -> skip :: else -> break od }\n"
    "active proctype B() { x = 1 }\n"
    "ltl live { <> (x == 1) }\n"
)

NP_MODEL = (
    "byte y = 0;\n"
    "active proctype A() { do :: y = 1 - y od }\n"
)

DEADLOCK_MODEL = (
    "bool go = false;\n"
    "active proctype A() { go -> skip }\n"
)


@needs_spin
def test_named_ltl_selects_requested_claim_and_fails_closed(tmp_path):
    model = _model(tmp_path, TWO_CLAIMS, "two.pml")
    res_gl1 = SpinAdapter().run_checks(
        ProtocolSpec("two", checks=(Check("c1", "pass", "liveness", ltl="gl1"),)), model
    )
    assert res_gl1[0].status is Status.PASS and res_gl1[0].ok and res_gl1[0].exhaustive

    res_gl2 = SpinAdapter().run_checks(
        ProtocolSpec("two", checks=(Check("c2", "violation", "liveness", ltl="gl2"),)), model
    )
    assert res_gl2[0].status is Status.COUNTEREXAMPLE and res_gl2[0].ok and res_gl2[0].exhaustive

    # Missing LTL claim fails closed as TOOL_ERROR (never silently verifies default claim)
    missing = SpinAdapter().run_checks(
        ProtocolSpec("two", checks=(Check("c3", "pass", "liveness", ltl="no_such_claim"),)), model
    )
    assert missing[0].status is Status.TOOL_ERROR and not missing[0].exhaustive

    # Multiple claims with no ltl and no NOCLAIM fails closed
    ambig = SpinAdapter().run_checks(
        ProtocolSpec("two", checks=(Check("c4", "pass", "liveness"),)), model
    )
    assert ambig[0].status is Status.TOOL_ERROR and "never claims" in ambig[0].detail

    # Combining ltl with NOCLAIM fails closed
    conflict = SpinAdapter(cc_defines=("NOCLAIM",)).run_checks(
        ProtocolSpec("two", checks=(Check("c5", "pass", "safety", ltl="gl1"),)), model
    )
    assert conflict[0].status is Status.TOOL_ERROR and "NOCLAIM" in conflict[0].detail


@needs_spin
def test_cc_defines_go_to_gcc_only_and_safety_noclaim_works(tmp_path):
    model = _model(tmp_path, TWO_CLAIMS, "two_cc.pml")
    a = SpinAdapter(cc_defines=("NOCLAIM", "COLLAPSE"))
    res = a.run_checks(ProtocolSpec("two", checks=(Check("safety", "pass", "safety"),)), model)
    assert res[0].status is Status.PASS and res[0].ok and res[0].exhaustive
    cap = a.capabilities()
    assert "cc:-DNOCLAIM" in cap.flags and "cc:-DCOLLAPSE" in cap.flags
    assert "-DNOCLAIM" not in cap.flags


@needs_spin
def test_fairness_non_progress_and_assertions_only_flags(tmp_path):
    fair_model = _model(tmp_path, FAIR_MODEL, "fair.pml")
    no_f = SpinAdapter().run_checks(
        ProtocolSpec("f", checks=(Check("live", "violation", "liveness", ltl="live", fairness=False),)),
        fair_model,
    )
    assert no_f[0].status is Status.COUNTEREXAMPLE and no_f[0].ok

    with_f = SpinAdapter().run_checks(
        ProtocolSpec("f", checks=(Check("live", "pass", "liveness", ltl="live", fairness=True),)),
        fair_model,
    )
    assert with_f[0].status is Status.PASS and with_f[0].ok

    np_model = _model(tmp_path, NP_MODEL, "np.pml")
    np_res = SpinAdapter(cc_defines=("NOCLAIM",)).run_checks(
        ProtocolSpec("np", checks=(Check("np1", "violation", "liveness", non_progress=True, fairness=True),)),
        np_model,
    )
    assert np_res[0].status is Status.COUNTEREXAMPLE and np_res[0].ok and "non-progress" in np_res[0].detail

    dl_model = _model(tmp_path, DEADLOCK_MODEL, "dl.pml")
    dl_default = SpinAdapter().run_checks(
        ProtocolSpec("dl", checks=(Check("d1", "violation", "safety"),)), dl_model
    )
    assert dl_default[0].status is Status.COUNTEREXAMPLE and dl_default[0].ok

    dl_inv = SpinAdapter().run_checks(
        ProtocolSpec("dl", checks=(Check("d2", "pass", "safety", assertions_only=True),)), dl_model
    )
    assert dl_inv[0].status is Status.PASS and dl_inv[0].ok


@needs_spin
def test_cache_hit_preserves_exhaustive_and_depth_metadata(tmp_path):
    cache = cache_mod.ResultCache(tmp_path / "cache")
    model = _model(tmp_path, SAFE)
    first = SpinAdapter(cache=cache)
    first.run_checks(ProtocolSpec("s", checks=(Check("p1"),)), model)
    first_cap = first.capabilities()
    assert first_cap.exhaustive is True and isinstance(first_cap.search_depth, int)

    second = SpinAdapter(cache=cache)
    res = second.run_checks(ProtocolSpec("s", checks=(Check("p1"),)), model)
    second_cap = second.capabilities()
    assert second.runs == 0 and second.hits == 1
    assert res[0].exhaustive is True
    assert second_cap.exhaustive is True
    assert second_cap.search_depth == first_cap.search_depth
