"""rco.lang.xcode: the Xcode and SDK versions of a macOS run (card 1442).

The macOS path (`xcodebuild -version`, `xcrun --show-sdk-version`) is untested:
this box and the Ubuntu CI runners are not macOS and do not have those tools.
"""
from __future__ import annotations

import platform

import pytest

from rco.lang import xcode


def run(argv):
    raise AssertionError(f"xcode.sdk must not run a tool off macOS, got {argv}")


@pytest.mark.skipif(platform.system() == "Darwin", reason="this asserts the off-macOS path")
def test_off_macos_nothing_runs_and_the_value_is_fixed():
    assert xcode.sdk(run) == b"not macOS"
