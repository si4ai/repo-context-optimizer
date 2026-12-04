"""rco.lang.swift.testenv: the pins `swift package resolve` writes (card 1422)."""
from __future__ import annotations

import json

from rco.lang.swift import testenv as sw


def run_ok(argv):
    return b""


def test_pins_are_hashed_in_a_stable_order(tmp_path):
    pins = [{"identity": "b", "state": {"revision": "2"}}, {"identity": "a", "state": {"revision": "1"}}]
    (tmp_path / "Package.resolved").write_text(json.dumps({"pins": pins, "version": 2}))
    first = sw.resolved(tmp_path, run_ok, ["Package.swift"])
    (tmp_path / "Package.resolved").write_text(json.dumps({"pins": pins[::-1], "version": 3, "originHash": "x"}))
    assert first is not None and sw.resolved(tmp_path, run_ok, ["Package.swift"]) == first


def test_version_1_pins_and_a_moved_revision(tmp_path):
    v1 = {"object": {"pins": [{"package": "dep", "state": {"branch": "main", "revision": "1"}}]}, "version": 1}
    (tmp_path / "Package.resolved").write_text(json.dumps(v1))
    one = sw.resolved(tmp_path, run_ok, ["Package.swift"])
    v1["object"]["pins"][0]["state"]["revision"] = "2"
    (tmp_path / "Package.resolved").write_text(json.dumps(v1))
    assert one is not None and sw.resolved(tmp_path, run_ok, ["Package.swift"]) not in (None, one)


def test_not_detected_without_a_package_or_swift(tmp_path):
    assert sw.resolved(tmp_path, run_ok, ["App.xcodeproj/project.pbxproj"]) is None
    assert sw.resolved(tmp_path, lambda argv: None, ["Package.swift"]) is None
    (tmp_path / "Package.resolved").write_text("not json")
    assert sw.resolved(tmp_path, run_ok, ["Package.swift"]) is None


def test_probe_is_the_xcode_toolchain(monkeypatch):
    import platform
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    seen = {"xcodebuild -version": b"Xcode 16.0"}
    run = lambda argv: seen.get(" ".join(argv))  # noqa: E731
    base = sw.probe(None, run)
    seen["xcodebuild -version"] = b"Xcode 16.1"
    assert sw.probe(None, run) != base
