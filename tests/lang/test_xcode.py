"""rco.lang.xcode: the Xcode and SDK versions of a macOS run (card 1442)."""
from __future__ import annotations

import platform

from rco.lang import xcode


def runner(outs):
    calls = []

    def run(argv):
        calls.append(" ".join(argv))
        return outs.get(" ".join(argv))
    return run, calls


def test_off_macos_nothing_runs_and_the_value_is_fixed(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    run, calls = runner({})
    assert xcode.sdk(run) == b"not macOS" and calls == []


def test_on_macos_each_tool_moves_the_value(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    outs = {"xcodebuild -version": b"Xcode 16.0", "xcrun --show-sdk-version": b"15.0"}
    base = xcode.sdk(runner(outs)[0])
    for tool in outs:
        moved = dict(outs, **{tool: b"changed"})
        assert xcode.sdk(runner(moved)[0]) != base, tool


def test_a_missing_tool_is_a_value_not_undetected(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    run, calls = runner({"xcrun --show-sdk-version": b"15.0"})  # command-line tools only: no xcodebuild
    out = xcode.sdk(run)
    assert out is not None and b"absent" in out
    assert calls == ["xcodebuild -version", "xcrun --show-sdk-version"]
