"""Toolchains the tests use that are not the first on PATH (card 1442).

Each case records a green tree, moves one thing the default digest did not read
before card 1442 while the git tree stays the same, and asserts that the digest
moves and `rco tests --passed` does not skip. The limits that stay documented
(`What is not detected` in docs/guide/test-environments.md) are pinned at the end:
a test fails when a limit is lifted without its docs line moving.

Validator reruns it with:

    python -m pytest tests/ci/test_env_nonpath.py -q
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from rco.ci import env, passed
from tests.ci.test_env_matrix import ROOT, TESTED, World, check, fixture


def recorded(tmp_path, monkeypatch, lang):
    w = World(monkeypatch, lang)
    repo, c0, c1 = fixture(tmp_path, lang, True)
    TESTED.add(c1)
    before = env.detect(repo, c1)
    assert before.digest is not None, before.undetected
    return w, repo, c0, c1, passed.record(repo, c1, before)


def moved(repo, c0, c1, rec, before: str | None):
    """The digest differs from `before` (a digest) and the pass record no longer skips."""
    after = env.detect(repo, c1)
    assert after.digest not in (None, before)
    check(repo, c0, c1, rec.name(), skips=False)


def test_a_jdk_gradle_properties_names_changes_the_digest(tmp_path, monkeypatch):
    """The tree keys `org.gradle.java.home=...`, not the JDK it names."""
    w, repo, c0, c1, rec = recorded(tmp_path, monkeypatch, "java")
    jdk = str(tmp_path / "jdk21")
    (repo / "gradle.properties").write_text(f"org.gradle.java.home={jdk}\n")
    java = os.path.join(jdk, "bin", "java") + " -version"
    assert env.detect(repo, c1).digest is None  # a JDK rco cannot run: not detected, the tests run
    w.out[java] = b'openjdk version "21.0.4"'
    with_21 = env.detect(repo, c1)
    assert with_21.digest not in (None, rec.env)
    w.out[java] = b'openjdk version "21.0.5"'  # the JDK upgraded in place, the properties file the same
    moved(repo, c0, c1, rec, with_21.digest)


def test_a_dotnet_sdk_outside_path_changes_the_digest(tmp_path, monkeypatch):
    """A global.json SDK installed under DOTNET_ROOT, not under PATH's dotnet."""
    w, repo, c0, c1, rec = recorded(tmp_path, monkeypatch, "csharp")
    root = tmp_path / "dotnet"
    monkeypatch.setenv("DOTNET_ROOT", str(root))
    exe = os.path.join(root, "dotnet")
    assert env.detect(repo, c1).digest is None  # no dotnet there: not detected
    w.out[f"{exe} --version"] = b"8.0.100"
    w.out[f"{exe} --list-sdks"] = b"8.0.100 [x]"
    with_8 = env.detect(repo, c1)
    assert with_8.digest not in (None, rec.env)
    w.out[f"{exe} --list-sdks"] = b"8.0.100 [x]\n9.0.100 [x]"
    moved(repo, c0, c1, rec, with_8.digest)


@pytest.mark.parametrize("var", ["Configuration", "Platform", "TargetFramework", "RuntimeIdentifier"])
def test_msbuild_environment_properties_change_the_digest(tmp_path, monkeypatch, var):
    w, repo, c0, c1, rec = recorded(tmp_path, monkeypatch, "csharp")
    monkeypatch.setenv(var, "Release")
    moved(repo, c0, c1, rec, rec.env)


@pytest.mark.parametrize("lang", ["swift", "c"])
@pytest.mark.parametrize("tool", ["xcodebuild -version", "xcrun --show-sdk-version"])
def test_the_xcode_sdk_changes_the_digest_on_macos(tmp_path, monkeypatch, lang, tool):
    w, repo, c0, c1, rec = recorded(tmp_path, monkeypatch, lang)
    w.plat["system"] = "Darwin"
    w.out.update({"xcodebuild -version": b"Xcode 16.0", "xcrun --show-sdk-version": b"15.0"})
    on_macos = env.detect(repo, c1)
    assert on_macos.digest not in (None, rec.env)
    w.out[tool] = b"Xcode 16.1"
    moved(repo, c0, c1, rec, on_macos.digest)


@pytest.mark.parametrize("lang", ["swift", "c"])
def test_off_macos_the_xcode_probe_does_not_move_the_digest(tmp_path, monkeypatch, lang):
    w, repo, c0, c1, rec = recorded(tmp_path, monkeypatch, lang)
    w.out["xcodebuild -version"] = b"Xcode 16.1"  # never run off macOS
    assert env.detect(repo, c1).digest == rec.env
    check(repo, c0, c1, rec.name(), skips=True)


@pytest.mark.parametrize("tool", ["gcc --version", "clang --version", "pkg-config --version"])
def test_native_toolchain_versions_change_the_digest(tmp_path, monkeypatch, tool):
    w, repo, c0, c1, rec = recorded(tmp_path, monkeypatch, "c")
    w.out.update({"gcc --version": b"gcc 13.2", "clang --version": b"clang 18.1", "pkg-config --version": b"1.8.1"})
    base = env.detect(repo, c1)
    assert base.digest not in (None, rec.env)  # installing them is a change
    w.out[tool] = b"changed"
    moved(repo, c0, c1, rec, base.digest)


def test_a_system_library_upgrade_changes_the_digest(tmp_path, monkeypatch):
    w, repo, c0, c1, rec = recorded(tmp_path, monkeypatch, "c")
    w.out["pkg-config --list-all"] = b"openssl OpenSSL\n"
    w.out["pkg-config --modversion openssl"] = b"3.0.13\n"
    base = env.detect(repo, c1)
    assert base.digest not in (None, rec.env)
    w.out["pkg-config --modversion openssl"] = b"3.0.14\n"
    moved(repo, c0, c1, rec, base.digest)


def test_a_bundler_variable_outside_the_four_defaults_changes_the_digest(tmp_path, monkeypatch):
    w, repo, c0, c1, rec = recorded(tmp_path, monkeypatch, "ruby")
    monkeypatch.setenv("BUNDLE_DEPLOYMENT", "true")
    moved(repo, c0, c1, rec, rec.env)


# What stays documented as a limit, and why: each is a choice made on a command line, a
# download Gradle makes by itself, or a property no listing names. The line in `What is not
# detected` is the contract, so lifting a limit means moving its line.
LIMITS = {
    "Gradle toolchains": "java { toolchain",
    "cargo features, +TOOLCHAIN and --config": "`cargo +TOOLCHAIN`",
    "go build tags": "Go build tags",
    "php -d": "`-d` options",
    "python extras and test-only variables": "Python extras",
    "other MSBuild properties": "add any other your build reads",
    "libraries without a pkg-config file": "without a `pkg-config` file",
    "a Ruby path gem with a Gemfile.lock": "with one, the tree keys the resolved set",
}


def _not_detected() -> str:
    text = (ROOT / "docs/guide/test-environments.md").read_text(encoding="utf-8")
    return text.split("## What is not detected", 1)[1].split("\n## ", 1)[0]


@pytest.mark.parametrize("limit", sorted(LIMITS))
def test_each_remaining_limit_is_still_documented(limit):
    assert LIMITS[limit] in _not_detected(), limit


def test_the_items_card_1442_moved_into_the_defaults_are_no_longer_listed_as_limits():
    section = _not_detected()
    for gone in ("a .NET SDK pinned in `global.json` but not on `PATH`", "cmd:xcodebuild -version",
                 "`BUNDLE_*` variables other than the four defaults"):
        assert gone not in section, gone


def test_a_command_line_choice_cannot_move_the_digest(tmp_path, monkeypatch):
    """The limit, pinned by behaviour: a Gradle toolchain JDK that is downloaded under the
    Gradle user home, and cargo features chosen on the command line, leave the digest as it was."""
    w, repo, c0, c1, rec = recorded(tmp_path, monkeypatch, "java")
    home = tmp_path / "gradle-home"
    (home / "jdks" / "eclipse_adoptium-21").mkdir(parents=True)
    monkeypatch.setenv("GRADLE_USER_HOME", str(home))
    assert env.detect(repo, c1).digest == rec.env
    check(repo, c0, c1, rec.name(), skips=True)
    names = env.default_components(["tests/foo.rs"])
    assert not [c for c in names if "feature" in c.lower() or "+" in c], names
