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


@pytest.mark.parametrize(("line", "named"), [
    ("org.gradle.java.home=/opt/jdk21", "/opt/jdk21"),
    ("  org.gradle.java.home : /opt/jdk21  ", "/opt/jdk21"),
    ("org.gradle.java.home=C\\:\\\\jdk21", "C:\\jdk21"),
    ("org.gradle.java.home=/a\norg.gradle.java.home=/b", "/b"),
    ("# org.gradle.java.home=/opt/jdk21", ""),
    ("org.gradle.java.homes=/opt/jdk21\norg.gradle.daemon=true", ""),
])
def test_org_gradle_java_home_is_read_from_gradle_properties(tmp_path, line, named):
    (tmp_path / "gradle.properties").write_text(line + "\n")
    assert jvm.java_home_property(tmp_path / "gradle.properties") == named
    assert jvm.java_home_property(tmp_path / "missing.properties") == ""



def _java_home() -> Path | None:
    """The JDK this box's `java` belongs to, or None when there is no java."""
    import shutil
    import subprocess
    exe = shutil.which("java")
    if not exe:
        return None
    shown = subprocess.run([exe, "-XshowSettings:properties", "-version"],
                           capture_output=True, text=True, check=False)
    for line in (shown.stdout + shown.stderr).splitlines():
        if "java.home =" in line:
            return Path(line.split("=", 1)[1].strip())
    return Path(exe).resolve().parent.parent


def test_the_real_jdk_org_gradle_java_home_names_is_in_the_probe(tmp_path, monkeypatch):
    """Uses this box's real JDK, not a faked `java -version`."""
    home = _java_home()
    if home is None:
        pytest.skip("no java on this box")
    monkeypatch.delenv("JAVA_HOME", raising=False)
    gh = tmp_path / "gh"
    gh.mkdir()
    monkeypatch.setenv("GRADLE_USER_HOME", str(gh))
    from rco.ci.env import _run
    run = lambda argv: _run(list(argv), tmp_path)  # noqa: E731
    base = jvm.probe(tmp_path, run)
    (tmp_path / "gradle.properties").write_text(f"org.gradle.java.home={home.as_posix()}\n")
    named = jvm.probe(tmp_path, run)
    ver = _run([str(home / "bin" / "java"), "-version"], tmp_path)
    assert named not in (None, base) and ver and ver in named
    (gh / "gradle.properties").write_text(f"org.gradle.java.home={home.as_posix()}\n")
    (tmp_path / "gradle.properties").unlink()
    from_user = jvm.probe(tmp_path, run)
    assert from_user not in (None, base) and ver in from_user


def test_a_missing_jdk_org_gradle_java_home_names_is_not_detected(tmp_path, monkeypatch):
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setenv("GRADLE_USER_HOME", str(tmp_path / "gh"))
    (tmp_path / "gh").mkdir()
    (tmp_path / "gradle.properties").write_text(f"org.gradle.java.home={tmp_path / 'missing-jdk'}\n")
    from rco.ci.env import _run
    assert jvm.probe(tmp_path, lambda argv: _run(list(argv), tmp_path)) is None
