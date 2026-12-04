"""rco.lang.c.testenv: the compilers and system libraries a C build uses (card 1442).

Runs the real `gcc` and `pkg-config` on this box. `clang` and the Xcode SDK are
untested as installed tools: this box has no clang and is not macOS.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from rco.ci.env import _run
from rco.lang.c import testenv as c


def probe() -> bytes:
    cwd = Path(".").resolve()
    return c.probe(cwd, lambda argv: _run(list(argv), cwd))


def _out(argv: list[str]) -> bytes:
    return subprocess.check_output(argv, stderr=subprocess.STDOUT)


def _runnable(argv: list[str]) -> bool:
    try:
        subprocess.check_output(argv, stderr=subprocess.STDOUT)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def test_real_gcc_and_pkg_config_are_in_the_probe():
    if not _runnable(["gcc", "--version"]) or not _runnable(["pkg-config", "--version"]):
        pytest.skip("needs a real gcc and pkg-config this process can run (on Windows, pkg-config is a PATH name CreateProcess cannot execute)")
    out = probe()
    assert out is not None
    assert _out(["gcc", "--version"]) in out
    assert _out(["pkg-config", "--version"]).strip() in out
    listed = _out(["pkg-config", "--list-all"])
    assert listed in out
    assert b"pkg-config libraries" in out


def test_a_compiler_that_is_not_installed_reads_as_absent():
    out = probe()
    if shutil.which("clang") is None:
        assert b"clang --version\nabsent" in out
    else:
        assert _out(["clang", "--version"]) in out


def test_off_macos_the_xcode_portion_is_fixed():
    import platform
    if platform.system() == "Darwin":
        return
    assert b"xcode\nnot macOS" in probe()
