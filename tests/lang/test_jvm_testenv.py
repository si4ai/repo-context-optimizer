"""rco.lang.jvm_testenv: Gradle projects, the Maven resolved set, the JAVA_HOME probe (card 1422)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from rco.lang import jvm_testenv as jvm

HEADER = b"[INFO] --- dependency:3.7.0:list (default-cli) @ %s ---\n"
MVN = "mvn.cmd" if os.name == "nt" else "mvn"  # what jvm.maven() runs when no wrapper is committed


def runner(outs: dict[str, bytes | None]):
    calls: list[str] = []

    def run(argv):
        calls.append(" ".join(argv))
        return outs.get(" ".join(argv))
    return run, calls


@pytest.mark.parametrize(("paths", "want"), [
    (["settings.gradle", "build.gradle", "app/build.gradle.kts", "lib/src/main/java/L.java"], {"", "app", "lib"}),
    (["settings.gradle.kts", "core/src/test/kotlin/T.kt"], {"core"}),  # no build file of its own
    (["build.gradle", "src/test/fixtures/demo/build.gradle"], {""}),  # a fixture build is not a project
    (["pom.xml", "src/main/java/A.java"], set()),  # not a Gradle build: the root lock rule applies
])
def test_gradle_projects(paths, want):
    assert jvm.projects(paths) == want


def test_maven_list_is_the_module_headers_and_resolved_lines():
    listed = (b"[INFO] Scanning for projects...\n" + HEADER % b"app" +
              b"[INFO] The following files have been resolved:\n"
              b"[INFO]    org.example:lib:jar:1.1:compile -- module lib\n"
              b"[INFO] Total time:  9.877 s\n[INFO] Finished at: 2026-12-03T08:41:04-08:00\n")
    run, calls = runner({f"{MVN} -B --version": b"Apache Maven 3.9.9", f"{MVN} -B -ntp dependency:list": listed})
    out = jvm.resolved(Path("."), run, ["pom.xml"])
    assert out == b"Apache Maven 3.9.9\0@ app\norg.example:lib:jar:1.1:compile -- module lib"
    later = listed.replace(b"9.877", b"3.1").replace(b"08:41:04", b"09:00:00")
    run2, _ = runner({f"{MVN} -B --version": b"Apache Maven 3.9.9", f"{MVN} -B -ntp dependency:list": later})
    assert jvm.resolved(Path("."), run2, ["pom.xml"]) == out  # timing lines are not hashed


@pytest.mark.parametrize(("dep", "detected"), [
    (b"org.example:lib:jar:tests:1.0-SNAPSHOT:test", False),  # with a classifier
    (b"org.example:app:jar:1.0-SNAPSHOT:compile", True),  # this build's own module
    (b"org.example:lib:jar:1.0:test", True),
])
def test_maven_snapshots(dep, detected):
    listed = HEADER % b"app" + b"[INFO]    " + dep + b"\n"
    run, _ = runner({f"{MVN} -B --version": b"v", f"{MVN} -B -ntp dependency:list": listed})
    assert (jvm.resolved(Path("."), run, ["pom.xml"]) is not None) == detected


@pytest.mark.skipif(os.name == "nt", reason="the POSIX wrapper name")
def test_the_maven_wrapper_runs_when_committed():
    assert jvm.maven(["pom.xml", "mvnw"]) == ["./mvnw"]
    assert jvm.maven(["pom.xml"]) == ["mvn"]


@pytest.mark.skipif(os.name != "nt", reason="the Windows wrapper name")
def test_the_maven_wrapper_runs_when_committed_on_windows():
    assert jvm.maven(["pom.xml", "mvnw.cmd"]) == ["mvnw.cmd"]
    assert jvm.maven(["pom.xml"]) == ["mvn.cmd"]


def test_gradle_and_other_builds_have_no_resolved_set():
    run, calls = runner({})
    assert jvm.resolved(Path("."), run, ["pom.xml", "build.gradle"]) is None
    assert jvm.resolved(Path("."), run, ["BUILD.bazel", "src/A.java"]) is None
    assert calls == []


def test_probe_reads_java_home_and_the_gradle_user_home(tmp_path, monkeypatch):
    monkeypatch.delenv("JAVA_HOME", raising=False)
    home = tmp_path / "gh"
    monkeypatch.setenv("GRADLE_USER_HOME", str(home))
    run, _ = runner({})
    base = jvm.probe(tmp_path, run)
    assert base == b"JAVA_HOME unset"
    (home / "init.d").mkdir(parents=True)
    assert jvm.probe(tmp_path, run) == base  # an empty init.d is the same
    (home / "init.d" / "ci.gradle").write_text("allprojects { }\n")
    assert jvm.probe(tmp_path, run) != base
    monkeypatch.setenv("JAVA_HOME", str(tmp_path / "jdk"))
    assert jvm.probe(tmp_path, run) is None  # no java there: not detected
