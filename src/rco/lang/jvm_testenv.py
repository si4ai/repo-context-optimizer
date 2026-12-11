"""What Java and Kotlin tests depend on beyond the tree and `java -version` (card 1422).

probe: the `probe:java` component. Gradle and Maven start the JDK at
JAVA_HOME, not the `java` first on PATH, so its `java -version` is read
when JAVA_HOME is set; and the Gradle user home's gradle.properties and
init.d scripts, which set project properties and change the build for
every project on the machine. The `org.gradle.java.home` that a
gradle.properties names (the tree's, the Gradle user home's) is a JDK Gradle
starts instead of JAVA_HOME's; that JDK's `java -version` is read too (card
1442), and one rco cannot run is not detected. A JDK that Gradle's toolchains
resolve or download on its own (`java { toolchain { ... } }`) is still not
read. ORG_GRADLE_PROJECT_* (a Gradle project property each) is the
`env:ORG_GRADLE_PROJECT_*` default.

projects: a Gradle lock is per project: each project directory keeps its
own gradle.lockfile, so the tree keys the resolved set only when every
project has one. A project is a directory with a Gradle build file or a
`src/main` or `src/test` source set (a subproject configured from the
root's `subprojects {}` has no build file of its own).

resolved (TestEnv.installed_probe): Maven has no lock file. For a Maven build (pom.xml at the root,
no Gradle build there) `mvn dependency:list` resolves the set now, ranges
included; the module headers and the resolved lines are hashed with
`mvn --version` (the Maven version picks the default plugin versions). A
SNAPSHOT dependency that is not a module of this build is not detected: its
bytes change under one version. Without mvn (or ./mvnw) it is not
detected. A Gradle build without locks is not detected.
"""
from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath
from typing import Callable, Sequence

from rco.core import textio

Run = Callable[[Sequence[str]], "bytes | None"]

GRADLE_BUILD = ("build.gradle", "build.gradle.kts")
GRADLE_ROOT = (*GRADLE_BUILD, "settings.gradle", "settings.gradle.kts")
_MODULE = re.compile(rb"^\[INFO\] --- .*:list .*@ (\S+) ---\s*$")
_RESOLVED = re.compile(rb"^\[INFO\] {4}(\S.*?)\s*$")


_JAVA_HOME_KEY = re.compile(r"^[ \t]*org\.gradle\.java\.home[ \t]*[=:][ \t]*(.*?)[ \t]*$")


def java_home_property(props: Path) -> str:
    """The `org.gradle.java.home` of a gradle.properties file ('' when it has none)."""
    try:
        lines = textio.decode_outside(textio.read_outside(props)).splitlines()
    except OSError:
        return ""
    value = ""
    for line in lines:  # the last assignment wins, as in java.util.Properties
        m = _JAVA_HOME_KEY.match(line)
        if m:
            value = re.sub(r"\\(.)", r"\1", m.group(1))  # a properties file escapes : and \
    return value


def probe(top: Path, run: Run) -> bytes | None:
    """JAVA_HOME's `java -version` and the Gradle user home."""
    out = []
    home = os.environ.get("JAVA_HOME", "")
    if home:
        v = run([os.path.join(home, "bin", "java"), "-version"])
        if v is None:
            return None  # JAVA_HOME names no JDK rco can run: not detected
        out.append(b"JAVA_HOME java -version\n" + v)
    else:
        out.append(b"JAVA_HOME unset")
    gh = Path(os.environ.get("GRADLE_USER_HOME") or Path.home() / ".gradle")
    for where, props in (("tree", top / "gradle.properties"), ("user home", gh / "gradle.properties")):
        named = java_home_property(props)
        if named:
            v = run([os.path.join(named, "bin", "java"), "-version"])
            if v is None:
                return None  # a JDK gradle.properties names that rco cannot run: not detected
            out.append(textio.key_bytes(f"{where} org.gradle.java.home java -version\n") + v)
    for f in [gh / "gradle.properties", *sorted((gh / "init.d").glob("*"))]:
        try:
            out.append(textio.key_bytes(f"{f.relative_to(gh).as_posix()}\n") + f.read_bytes())
        except (OSError, ValueError):
            continue
    return b"\1".join(out)


def projects(paths: Sequence[str]) -> set[str]:
    """The Gradle project directories of a tree ('' is the root)."""
    from rco.ci.env import _NOT_SOURCE
    out: set[str] = set()
    for p in paths:
        parts = PurePosixPath(p).parts
        if _NOT_SOURCE.intersection(parts[:-1]):
            continue
        if parts[-1] in GRADLE_BUILD:
            out.add("/".join(parts[:-1]))
        for i in range(len(parts) - 2):
            if parts[i] == "src" and parts[i + 1] in ("main", "test"):
                out.add("/".join(parts[:i]))
                break
    if out and not any(p in paths for p in GRADLE_ROOT):
        return set()  # no Gradle build at the root: not a Gradle tree, its locks rule does not apply
    return out


def maven(paths: Sequence[str]) -> list[str]:
    """The Maven command the build's own tests run: its wrapper when committed."""
    if os.name == "nt":
        return ["mvnw.cmd"] if "mvnw.cmd" in paths else ["mvn.cmd"]
    return ["./mvnw"] if "mvnw" in paths else ["mvn"]


def resolved(top: Path, run: Run, paths: Sequence[str]) -> bytes | None:
    """The Maven build's resolved dependencies, or None (not detected)."""
    if "pom.xml" not in paths or any(p in paths for p in GRADLE_ROOT):
        return None  # Gradle without locks, Bazel, plain javac: not detected
    mvn = maven(paths)
    version = run([*mvn, "-B", "--version"])
    listed = run([*mvn, "-B", "-ntp", "dependency:list"])
    if version is None or listed is None:
        return None
    modules: set[bytes] = set()
    lines: list[bytes] = []
    for line in listed.partition(b"\0")[0].splitlines():
        m = _MODULE.match(line)
        if m:
            modules.add(m.group(1))
            lines.append(b"@ " + m.group(1))
            continue
        r = _RESOLVED.match(line)
        if r:
            lines.append(r.group(1))
    if not modules:
        return None  # no dependency:list output to read
    for dep in lines:
        f = dep.split(b" ")[0].split(b":")
        if len(f) >= 4 and any(x.endswith(b"SNAPSHOT") for x in f[3:]) and f[1] not in modules:
            return None  # a SNAPSHOT from outside the build: same version, other bytes
    return version + b"\0" + b"\n".join(lines)
