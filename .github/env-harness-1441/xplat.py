"""Card 1441: the JVM/C#/Swift after harness (envcheck V*, K*, C*, S*), portable to
macOS and Windows runners. Same method as /workspace/bui70/notes/harness: record a
pass with the real rco, change one thing, ask `rco tests HEAD HEAD --passed` again.
Real tools only (the runner's JDKs, Maven, Gradle, dotnet, swift); no shell shims."""
import json, os, platform, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
RCO = os.environ["RCO_BIN"]
TMP = Path(tempfile.gettempdir()) / "xp1441"
shutil.rmtree(TMP, ignore_errors=True); TMP.mkdir(parents=True)
WIN = os.name == "nt"
BASE_ENV = dict(os.environ)
BASE_ENV["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"; BASE_ENV["DOTNET_NOLOGO"] = "1"
for k in ("JAVA_HOME", "GRADLE_OPTS", "MAVEN_OPTS", "MAVEN_ARGS", "RCO_TESTS_LEG"):
    BASE_ENV.pop(k, None)
for k in list(BASE_ENV):
    if k.startswith(("ORG_GRADLE_PROJECT_", "DOTNET_ROLL", "DOTNET_SYSTEM_GLOB")):
        BASE_ENV.pop(k)
def which(t, path=None): return shutil.which(t, path=path or BASE_ENV["PATH"])
def sh(cmd, cwd, env=None, check=True):
    if isinstance(cmd, list) and which(cmd[0]): cmd = [which(cmd[0])] + cmd[1:]
    p = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True, text=True, env=env or BASE_ENV)
    if check and p.returncode: raise RuntimeError(f"{cmd}: {p.stdout[-600:]} {p.stderr[-600:]}")
    return p
def git_commit(d, msg): sh(f"git add -A && git -c user.name=x -c user.email=x@example.com commit -qm {msg}", d)
def mkrepo(files, setup=None):
    d = Path(tempfile.mkdtemp(prefix="hb-", dir=TMP))
    for p, body in files.items():
        f = d / p; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(body)
    (d / ".gitignore").write_text("bin/\nobj/\ntarget/\n.build/\n" + ("Package.resolved\n" if "Package.swift" in files and "Package.resolved" not in files else ""))
    sh("git init -q", d); git_commit(d, "i")
    if setup: setup(d)
    return d
def env_with(over):
    e = dict(BASE_ENV)
    for k, v in (over or {}).items():
        if v is None: e.pop(k, None)
        else: e[k] = v
    return e
def record(d, over): return json.loads(sh([RCO, "tests", "--record", "--format", "json"], d, env_with(over)).stdout)
def passed(d, rec, over): return json.loads(sh([RCO, "tests", "HEAD", "HEAD", "--passed", rec, "--format", "json"], d, env_with(over)).stdout)["passed"]
RESULTS = []
def scenario(name, files, a=None, b=None, mutate=None, should_rerun=True, setup=None):
    try:
        d = mkrepo(files, setup)
        ra = record(d, a)
        if mutate: mutate(d)
        pb = passed(d, ra["record"], b if b is not None else a)
        rb = record(d, b if b is not None else a)
    except Exception as e:
        RESULTS.append((name, "ERROR", str(e)[:300], "", "")); return
    ea, eb = ra["env"], rb["env"]
    changed = [c["name"] for c, c2 in zip(ea["components"], eb["components"]) if c["sha"] != c2["sha"]]
    mode = pb["mode"]
    if ea["digest"] is None: verdict = "ENVNONE (always runs)" + ("" if should_rerun else " = false miss")
    elif should_rerun and mode == "skip": verdict = "FALSE SKIP"
    elif not should_rerun and mode != "skip": verdict = "false miss"
    else: verdict = "ok"
    RESULTS.append((name, verdict, mode, ",".join(changed) or "-", ",".join(ea["undetected"]) or "-"))
def skipped(name, why): RESULTS.append((name, "NOT RUN", why, "", ""))

# ---------- Java / Kotlin ----------
FREPO = TMP / "frepo"
M2 = Path.home() / ".m2/repository/com/example/hb"
def deploy_lib(version):
    jar = TMP / f"lib-{version}.jar"
    with zipfile.ZipFile(jar, "w") as z: z.writestr("hb/Lib.txt", version)
    sh(["mvn", "-B", "-q", "deploy:deploy-file", f"-Durl={FREPO.as_uri()}", "-DgroupId=com.example.hb",
        "-DartifactId=lib", f"-Dversion={version}", "-Dpackaging=jar", f"-Dfile={jar}", "-DgeneratePom=true"], TMP)
POM = f"""<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.example.hb</groupId><artifactId>app</artifactId><version>1.0</version>
  <repositories><repository><id>hb</id><url>{FREPO.as_uri()}</url></repository></repositories>
  <dependencies><dependency><groupId>com.example.hb</groupId><artifactId>lib</artifactId><version>[1.0,2.0)</version></dependency></dependencies>
</project>
"""
JV = {"pom.xml": POM, "src/main/java/A.java": "class A {}\n", "src/test/java/ATest.java": "class ATest {}\n"}
JG = {"build.gradle": "\n", "gradle.lockfile": "empty=\n", "src/main/java/A.java": "class A {}\n", "src/test/java/ATest.java": "class ATest {}\n"}
JDKS = sorted({v for k, v in os.environ.items() if k.startswith("JAVA_HOME_") and os.path.isdir(v)})
HAVE_MVN = bool(which("mvn") and which("java"))
if HAVE_MVN:
    shutil.rmtree(M2, ignore_errors=True); deploy_lib("1.0")
    scenario("V0 maven, no lock possible: same env", JV, {}, should_rerun=False)
    scenario("V0b maven: range [1.0,2.0) resolves 1.1 after a new release (tree unchanged)", JV, {}, mutate=lambda d: (deploy_lib("1.1"), shutil.rmtree(M2, ignore_errors=True)))
else:
    skipped("V0/V0b maven", "no mvn or java on PATH")
scenario("V1 gradle.lockfile control", JG, {}, should_rerun=False)
if len(JDKS) >= 2:
    scenario(f"V3 JAVA_HOME: real JDK {Path(JDKS[0]).name} -> real JDK {Path(JDKS[-1]).name} (PATH java unchanged)", JG, {"JAVA_HOME": JDKS[0]}, {"JAVA_HOME": JDKS[-1]})
    KT = {"build.gradle.kts": "\n", "gradle.lockfile": "empty=\n", "src/main/kotlin/A.kt": "class A\n", "src/test/kotlin/ATest.kt": "class ATest\n"}
    scenario("K3 kotlin JAVA_HOME -> another real JDK", KT, {"JAVA_HOME": JDKS[0]}, {"JAVA_HOME": JDKS[-1]})
else:
    skipped("V3/K3 JAVA_HOME swap", f"fewer than two JAVA_HOME_* JDKs on this runner: {JDKS}")
scenario("V4 ORG_GRADLE_PROJECT_profile unset -> ci", JG, {}, {"ORG_GRADLE_PROJECT_profile": "ci"})
scenario("V4b GRADLE_OPTS unset -> -Dorg.gradle.project.profile=ci", JG, {}, {"GRADLE_OPTS": "-Dorg.gradle.project.profile=ci"})
scenario("V4c MAVEN_ARGS unset -> -Pci (maven)", JV, {}, {"MAVEN_ARGS": "-Pci"})
GH = TMP / "gradlehome"; GH.mkdir(exist_ok=True); (GH / "gradle.properties").write_text("profile=dev\n")
scenario("V4d GRADLE_USER_HOME gradle.properties profile=dev -> ci", JG, {"GRADLE_USER_HOME": str(GH)},
         mutate=lambda d: (GH / "gradle.properties").write_text("profile=ci\n"))
MULTI = {"settings.gradle": "include 'app', 'lib'\n", "build.gradle": "\n", "gradle.lockfile": "empty=\n",
         "app/build.gradle": "\n", "app/src/test/java/ATest.java": "class ATest {}\n",
         "lib/build.gradle": "\n", "lib/src/main/java/L.java": "class L {}\n"}
scenario("V5a gradle multi-project: root locked, app/ and lib/ unlocked", MULTI, {})
scenario("V5b gradle multi-project: root, app/, lib/ all locked (control)", {**MULTI, "app/gradle.lockfile": "empty=\n", "lib/gradle.lockfile": "empty=\n"}, {}, should_rerun=False)
scenario("V5c gradle multi-project: only lib/ locked", {**{k: v for k, v in MULTI.items() if k != "gradle.lockfile"}, "lib/gradle.lockfile": "empty=\n"}, {})
if HAVE_MVN:
    SNAP = POM.replace("<version>[1.0,2.0)</version>", "<version>1.0-SNAPSHOT</version>")
    scenario("V6 maven: a SNAPSHOT dependency from outside the build", {**JV, "pom.xml": SNAP}, {}, setup=lambda d: deploy_lib("1.0-SNAPSHOT"))
    NOMVN = os.pathsep.join(dict.fromkeys(str(Path(which(t)).parent) for t in ("java", "git")))
    if not which("mvn", NOMVN):
        scenario("V7 maven: java on PATH, no mvn", JV, {"PATH": NOMVN})
    else:
        skipped("V7 maven without mvn", "mvn shares a directory with java or git on this runner")
KM = {**JV, "src/main/kotlin/K.kt": "class K\n", "src/test/kotlin/KTest.kt": "class KTest\n"}
scenario("K0 kotlin and java maven build: one lock: component", KM, {}, should_rerun=False)
scenario("K4 kotlin ORG_GRADLE_PROJECT_x set", {"build.gradle.kts": "\n", "gradle.lockfile": "empty=\n", "src/test/kotlin/ATest.kt": "class ATest\n"}, {}, {"ORG_GRADLE_PROJECT_x": "1"})

# ---------- C# ----------
FEED = TMP / "feed"
def pack_lib(version):
    d = TMP / f"libsrc-{version}"; shutil.rmtree(d, ignore_errors=True); d.mkdir()
    (d / "Hb.Lib.csproj").write_text(f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework><Version>{version}</Version></PropertyGroup></Project>\n')
    (d / "L.cs").write_text("namespace Hb; public static class L { }\n")
    sh(["dotnet", "pack", "-o", str(FEED), "-v", "q", "--nologo"], d)
NUGET = f'<configuration><packageSources><clear /><add key="hb" value="{FEED}" /></packageSources></configuration>\n'
CS = {"Foo.csproj": '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup>'
      '<ItemGroup><PackageReference Include="Hb.Lib" Version="1.*" /></ItemGroup></Project>\n',
      "nuget.config": NUGET, "Foo.cs": "class Foo {}\n", "tests/FooTests.cs": "class FooTests {}\n"}
CSL = {**CS, "packages.lock.json": '{"version": 1}\n'}
if which("dotnet"):
    shutil.rmtree(FEED, ignore_errors=True); FEED.mkdir(); pack_lib("1.0.0")
    shutil.rmtree(Path.home() / ".nuget/packages/hb.lib", ignore_errors=True)
    scenario("C0 csharp, no packages.lock.json: same env", CS, {}, should_rerun=False)
    scenario("C0b csharp: Version=\"1.*\" resolves 1.1.0 after a new release (tree unchanged)", CS, {},
             mutate=lambda d: (pack_lib("1.1.0"), shutil.rmtree(d / "obj", ignore_errors=True)))
    scenario("C1 csharp packages.lock.json control", CSL, {}, should_rerun=False)
    scenario("C2 DOTNET_SYSTEM_GLOBALIZATION_INVARIANT unset -> 1", CSL, {}, {"DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1"})
    scenario("C3 DOTNET_ROLL_FORWARD unset -> LatestMajor", CSL, {}, {"DOTNET_ROLL_FORWARD": "LatestMajor"})
    scenario("C3b DOTNET_ENVIRONMENT unset -> Staging", CSL, {}, {"DOTNET_ENVIRONMENT": "Staging"})
    skipped("C4 a second .NET runtime, same SDK", "needs a runtime install on the runner; pinned by test_envcheck_c4_* and the Linux table")
    MP = {"src/App/App.csproj": CS["Foo.csproj"], "src/App/packages.lock.json": '{"version": 1}\n',
          "src/App/A.cs": "class A {}\n", "tests/App.Tests/App.Tests.csproj": CS["Foo.csproj"],
          "tests/App.Tests/ATests.cs": "class ATests {}\n", "nuget.config": NUGET}
    def drift(version):
        def m(d):
            pack_lib(version)
            for o in list(d.rglob("obj")): shutil.rmtree(o, ignore_errors=True)
        return m
    scenario("C5a csharp: src/App locked, tests/App.Tests unlocked; 1.* resolves a new release", MP, {}, mutate=drift("1.2.0"))
    scenario("C5c csharp: both projects locked (control)", {**MP, "tests/App.Tests/packages.lock.json": '{"version": 1}\n'}, {}, should_rerun=False)
else:
    skipped("C* csharp", "no dotnet on PATH")

# ---------- Swift ----------
DEP = TMP / "hb-swiftdep"
def dep_tag(tag, first=False):
    if first:
        shutil.rmtree(DEP, ignore_errors=True); (DEP / "Sources/Dep").mkdir(parents=True)
        (DEP / "Package.swift").write_text('// swift-tools-version:5.9\nimport PackageDescription\nlet package = Package(name: "Dep", products: [.library(name: "Dep", targets: ["Dep"])], targets: [.target(name: "Dep")])\n')
        sh("git init -q -b main", DEP)
    (DEP / "Sources/Dep/Dep.swift").write_text(f'public let depVersion = "{tag}"\n')
    git_commit(DEP, tag); sh(f"git tag {tag}", DEP)
SW = {"Package.swift": '// swift-tools-version:5.9\nimport PackageDescription\nlet package = Package(name: "App", dependencies: [.package(url: "' + DEP.as_uri() + '", from: "1.0.0")], '
      'targets: [.target(name: "App", dependencies: [.product(name: "Dep", package: "hb-swiftdep")]), .testTarget(name: "AppTests", dependencies: ["App"])])\n',
      "Sources/App/App.swift": "import Dep\n", "Tests/AppTests/AppTests.swift": "import App\n"}
def fresh(d):
    shutil.rmtree(d / ".build", ignore_errors=True); (d / "Package.resolved").unlink(missing_ok=True)
if which("swift") and not WIN:
    dep_tag("1.0.0", first=True)
    scenario("S0 swift, no Package.resolved committed: same env", SW, {}, should_rerun=False)
    scenario("S0b swift: from 1.0.0 resolves 1.1.0 on a fresh checkout (tree unchanged)", SW, {}, mutate=lambda d: (dep_tag("1.1.0"), fresh(d)))
    scenario("S1 swift Package.resolved committed (control)", {**SW, "Package.resolved": '{"pins": [], "version": 2}\n'}, {}, should_rerun=False)
    scenario("S2 swift: a branch dependency moves on a fresh checkout", {**SW, "Package.swift": SW["Package.swift"].replace('from: "1.0.0"', 'branch: "main"')}, {}, mutate=lambda d: (dep_tag("1.2.0"), fresh(d)))
else:
    skipped("S* swift", "no swift on this runner" if not WIN else "Swift not run on Windows")

print(f"## {platform.system()} {platform.release()} {platform.machine()} ({os.environ.get('ImageOS', '')} {os.environ.get('ImageVersion', '')})\n")
print(f"rco: {sh([RCO, '--version'], TMP).stdout.strip()} at {os.environ.get('GITHUB_SHA', '?')[:12]}; python {sys.version.split()[0]}")
for t in ("java", "mvn", "gradle", "dotnet", "swift"):
    print(f"- {t}: {which(t) or 'not on PATH'}")
print(f"- JAVA_HOME_* JDKs: {', '.join(Path(j).name for j in JDKS) or 'none'}\n")
print("| scenario | verdict | --passed mode | components that moved | undetected at record |\n|---|---|---|---|---|")
for r in RESULTS: print("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ") for x in r) + " |")
