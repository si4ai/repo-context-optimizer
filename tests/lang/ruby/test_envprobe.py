"""The Ruby environment probes (card 1422): Bundler's settings files and the installed set."""
from __future__ import annotations

from pathlib import Path

import pytest

from rco.lang.ruby import envprobe


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    for name in ("BUNDLE_USER_CONFIG", "BUNDLE_USER_HOME", "BUNDLE_APP_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))  # what Path.home() reads on Windows
    (tmp_path / "home").mkdir()
    (tmp_path / "top").mkdir()
    return tmp_path


def top(tmp_path: Path) -> Path:
    return tmp_path / "top"


def test_the_local_settings_file_is_read(home):
    before = envprobe.runtime(top(home), None)
    (top(home) / ".bundle").mkdir()
    (top(home) / ".bundle/config").write_text('---\nBUNDLE_WITHOUT: "test"\n')
    after = envprobe.runtime(top(home), None)
    assert after != before and b"BUNDLE_WITHOUT" in after


def test_the_user_settings_file_is_read(home):
    before = envprobe.runtime(top(home), None)
    (home / "home/.bundle").mkdir()
    (home / "home/.bundle/config").write_text('---\nBUNDLE_PATH: "vendor/bundle"\n')
    assert envprobe.runtime(top(home), None) != before


def test_the_checkout_path_does_not_change_the_settings(home):
    for name in ("a", "b"):
        (home / name / ".bundle").mkdir(parents=True)
        (home / name / ".bundle/config").write_text(f'---\nBUNDLE_APP: "{home / name}/x"\n')
    assert envprobe.runtime(home / "a", None) == envprobe.runtime(home / "b", None)


def test_a_tree_without_a_gemfile_lists_the_system_gems_only(home):
    ran = []

    def run(argv):
        ran.append(argv)
        return b"rake (13.0.6)\n"

    assert envprobe.installed(top(home), run) == b"rake (13.0.6)\n"
    assert ran == [["gem", "list"]]


def test_a_gemfile_adds_the_bundle_so_vendor_bundle_is_seen(home):
    (top(home) / "Gemfile").write_text("source 'https://rubygems.org'\n")
    out = {"gem": b"rake (13.0.6)\n", "bundle": b"  * rake (13.2.1)\n"}

    def run(argv):
        return out[argv[0]]

    first = envprobe.installed(top(home), run)
    out["bundle"] = b"  * rake (13.3.0)\n"  # the vendored version moves; the system's does not
    assert envprobe.installed(top(home), run) != first


def test_a_bundle_that_cannot_list_is_not_detected(home):
    (top(home) / "Gemfile").write_text("")
    assert envprobe.installed(top(home), lambda argv: None if argv[0] == "bundle" else b"x") is None
    assert envprobe.installed(top(home), lambda argv: None) is None
