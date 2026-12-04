"""rco.lang.c.testenv: the compilers and system libraries a C build uses (card 1442)."""
from __future__ import annotations

import platform
from pathlib import Path

import pytest

from rco.lang.c import testenv as c

OUTS = {"gcc --version": b"gcc 13.2", "clang --version": b"clang 18.1", "pkg-config --version": b"1.8.1",
        "pkg-config --list-all": b"openssl OpenSSL - Secure Sockets Layer\nzlib zlib - compression\n",
        "pkg-config --modversion openssl zlib": b"3.0.13\n1.3\n"}


@pytest.fixture(autouse=True)
def linux(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Linux")


def probe(outs):
    return c.probe(Path("."), lambda argv: outs.get(" ".join(argv)))


@pytest.mark.parametrize("moved", sorted(OUTS))
def test_each_tool_and_library_version_moves_the_value(moved):
    assert probe(dict(OUTS, **{moved: b"changed"})) != probe(OUTS)


def test_a_library_installed_later_moves_the_value():
    after = dict(OUTS, **{"pkg-config --list-all": OUTS["pkg-config --list-all"] + b"libpng PNG - images\n",
                          "pkg-config --modversion openssl zlib libpng": b"3.0.13\n1.3\n1.6\n"})
    assert probe(after) != probe(OUTS)


def test_a_tool_that_is_not_installed_is_a_value_not_undetected():
    out = probe({})
    assert out is not None and out.count(b"absent") >= 4  # gcc, clang, pkg-config, its libraries
    assert out != probe(OUTS)


def test_versions_that_cannot_be_read_still_key_the_list():
    outs = {k: v for k, v in OUTS.items() if "modversion" not in k}
    assert probe(outs) is not None and probe(outs) != probe(OUTS)


def test_macos_adds_the_xcode_sdk(monkeypatch):
    base = probe(OUTS)
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    assert probe(dict(OUTS, **{"xcrun --show-sdk-version": b"15.0"})) != base
