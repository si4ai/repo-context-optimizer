"""Toolchains the tests use that are not the first on PATH (card 1442).

Real-tool cases run gcc, pkg-config, java and ruby, which this box has, and
assert that the digest moves or that the probe contains that tool's output.
Items whose tools are not on this box or the Ubuntu CI runners are listed
under "Untested" in docs/guide/test-environments.md, not exercised with a
faked command. The limits in "What is not detected" stay pinned here: a test
fails when a limit is lifted without its docs line moving.

Validator reruns it with:

    python -m pytest tests/ci/test_env_nonpath.py -q
"""
from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path

import pytest

from rco.ci import env, passed
from rco.lang.c import testenv as c_testenv
from tests.ci.test_env_matrix import ROOT, TESTED, check, fixture
from tests.ci.test_passed import write


def _repo(tmp_path: Path, lang: str, extra: dict[str, str] | None = None) -> tuple[Path, str, str]:
    """A language tree with a lock, no faked commands."""
    repo, c0, c1 = fixture(tmp_path, lang, True)
    if extra:
        c1 = write(repo, extra, "card 1442 extras")
    TESTED.add(c1)
    return repo, c0, c1


def recorded(tmp_path: Path, lang: str) -> tuple[Path, str, str, passed.Record]:
    repo, c0, c1 = _repo(tmp_path, lang)
    before = env.detect(repo, c1)
    assert before.digest is not None, before.undetected
    return repo, c0, c1, passed.record(repo, c1, before)


def test_a_real_jdk_org_gradle_java_home_names_changes_the_digest(tmp_path, monkeypatch):
    exe = shutil.which("java")
    if not exe:
        pytest.skip("no java on this box")
    shown = subprocess.run([exe, "-XshowSettings:properties", "-version"],
                           capture_output=True, text=True, check=False)
    home = None
    for line in (shown.stdout + shown.stderr).splitlines():
        if "java.home =" in line:
            home = line.split("=", 1)[1].strip()
    if not home:
        pytest.skip("java did not print java.home")
    home = Path(home).as_posix()  # a properties file reads a backslash as an escape
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setenv("GRADLE_USER_HOME", str(tmp_path / "gh"))
    (tmp_path / "gh").mkdir()
    repo, c0, c1, rec = recorded(tmp_path, "java")
    (repo / "gradle.properties").write_text(f"org.gradle.java.home={home}\n")
    named = env.detect(repo, c1)
    assert named.digest not in (None, rec.env)
    check(repo, c0, c1, rec.name(), skips=False)
    (repo / "gradle.properties").write_text(f"org.gradle.java.home={(tmp_path / 'missing-jdk').as_posix()}\n")
    missing = env.detect(repo, c1)
    assert missing.digest is None  # a JDK rco cannot run: not detected, the tests run


def test_msbuild_environment_properties_are_in_the_defaults():
    names = env.default_components(["tests/FooTests.cs"])
    for var in ("Configuration", "Platform", "TargetFramework", "RuntimeIdentifier"):
        assert f"env:{var}" in names, var


@pytest.mark.skipif(platform.system() == "Darwin", reason="this asserts the off-macOS path")
@pytest.mark.parametrize("lang", ["swift", "c"])
def test_off_macos_the_xcode_probe_keeps_the_digest(tmp_path, lang, monkeypatch):
    if lang == "swift" and not shutil.which("swift"):
        pytest.skip("no swift on this box; a swift tree would be envnone")
    if lang == "c" and not shutil.which("c++"):
        pytest.skip("no c++ on this box; a c tree is undetected (cmd:c++ --version)")
    repo, c0, c1, rec = recorded(tmp_path, lang)
    assert env.detect(repo, c1).digest == rec.env
    check(repo, c0, c1, rec.name(), skips=True)


def test_real_gcc_and_pkg_config_are_in_the_c_digest(tmp_path, monkeypatch):
    if not shutil.which("gcc") or not shutil.which("pkg-config"):
        pytest.skip("gcc or pkg-config is not on this box")
    try:
        subprocess.check_output(["gcc", "--version"], stderr=subprocess.STDOUT)
        subprocess.check_output(["pkg-config", "--version"], stderr=subprocess.STDOUT)
    except (OSError, subprocess.SubprocessError):
        pytest.skip("gcc or pkg-config is on PATH but this process cannot run it")
    monkeypatch.delenv("PKG_CONFIG_LIBDIR", raising=False)
    repo, c0, c1, rec = recorded(tmp_path, "c")
    out = c_testenv.probe(repo, lambda argv: env._run(list(argv), repo))
    gcc = subprocess.check_output(["gcc", "--version"], stderr=subprocess.STDOUT)
    assert gcc in out
    assert rec.env is not None
    monkeypatch.setenv("PKG_CONFIG_LIBDIR", str(tmp_path / "pc"))
    after = env.detect(repo, c1)
    assert after.digest not in (None, rec.env)
    check(repo, c0, c1, rec.name(), skips=False)


def test_a_bundler_variable_outside_the_four_defaults_changes_the_digest(tmp_path, monkeypatch):
    if not shutil.which("ruby"):
        pytest.skip("no ruby on this box")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    for name in ("BUNDLE_USER_CONFIG", "BUNDLE_USER_HOME", "BUNDLE_APP_CONFIG", "BUNDLE_DEPLOYMENT"):
        monkeypatch.delenv(name, raising=False)
    repo, c0, c1, rec = recorded(tmp_path, "ruby")
    monkeypatch.setenv("BUNDLE_DEPLOYMENT", "true")
    after = env.detect(repo, c1)
    assert after.digest not in (None, rec.env)
    check(repo, c0, c1, rec.name(), skips=False)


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

UNTESTED = {
    "Xcode SDK": "`xcodebuild -version`",
    ".NET SDK via DOTNET_ROOT": "`DOTNET_ROOT`",
    "clang when it is installed": "no `clang`",
    "a Ruby path gem's files": "Bundler (`bundle`)",
}


def _section(title: str) -> str:
    text = (ROOT / "docs/guide/test-environments.md").read_text(encoding="utf-8")
    return text.split(f"## {title}", 1)[1].split("\n## ", 1)[0]


@pytest.mark.parametrize("limit", sorted(LIMITS))
def test_each_remaining_limit_is_still_documented(limit):
    assert LIMITS[limit] in _section("What is not detected"), limit


def test_the_items_card_1442_moved_into_the_defaults_are_no_longer_listed_as_limits():
    section = _section("What is not detected")
    for gone in ("a .NET SDK pinned in `global.json` but not on `PATH`", "cmd:xcodebuild -version",
                 "`BUNDLE_*` variables other than the four defaults"):
        assert gone not in section, gone


@pytest.mark.parametrize("item", sorted(UNTESTED))
def test_each_untested_item_is_listed(item):
    assert UNTESTED[item] in _section("Untested"), item


def test_a_command_line_choice_cannot_move_the_digest(tmp_path, monkeypatch):
    """The limit, pinned by behaviour: a Gradle toolchain JDK that is downloaded under the
    Gradle user home, and cargo features chosen on the command line, leave the digest as it was."""
    if not shutil.which("java"):
        pytest.skip("no java on this box")
    home = tmp_path / "gradle-home"
    (home / "jdks" / "eclipse_adoptium-21").mkdir(parents=True)
    monkeypatch.setenv("GRADLE_USER_HOME", str(home))
    monkeypatch.delenv("JAVA_HOME", raising=False)
    repo, c0, c1, rec = recorded(tmp_path, "java")
    assert env.detect(repo, c1).digest == rec.env
    check(repo, c0, c1, rec.name(), skips=True)
    names = env.default_components(["tests/foo.rs"])
    assert not [c for c in names if "feature" in c.lower() or "+" in c], names
