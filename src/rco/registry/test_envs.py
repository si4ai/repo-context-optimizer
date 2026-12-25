from __future__ import annotations

from rco.lang.c import testenv as c_testenv
from rco.lang.csharp import testenv as csharp_testenv
from rco.lang import jvm_testenv
from rco.lang.python.envprobe import probe as python_env_probe
from rco.lang.doccomments import DocStyle, blocks as doc_blocks
from rco.lang.spec import Language, TestEnv, TestPatterns

_SLASH3 = DocStyle(("///",), ("/**",))


DOC_STYLES: dict[str, DocStyle] = {  # the doc comment markers of each language that has them
    "c": DocStyle(("///", "//!"), ("/**", "/*!")),
    "csharp": _SLASH3,
    "go": DocStyle(("//",)),
    "java": DocStyle(block=("/**",)),
    "js": DocStyle(block=("/**",)),
    "kotlin": DocStyle(block=("/**",)),
    "php": DocStyle(block=("/**",)),
    "ruby": DocStyle(("#",)),
    "rust": DocStyle(("///", "//!"), ("/**", "/*!")),
    "sh": DocStyle(("#",)),
    "swift": _SLASH3,
}


def _no_calls(text: str) -> set[str]:
    return set()


# The interpreters the tests may run in (PATH, in-tree venvs), their
# implementation, version and flags, and the installed set the project can
# import (rco.lang.python.envprobe), plus the variables that change how
# Python and pytest run.
PY_ENV = TestEnv(("probe:python", "env:PYTHONHASHSEED", "env:PYTHONOPTIMIZE", "env:PYTHONPATH",
                  "env:PYTEST_ADDOPTS"), probe=python_env_probe)


# PATH's java and JAVA_HOME's (Gradle and Maven start that one), the variables
# Gradle and Maven read project and build properties from, a lock in every
# Gradle project, and Maven's resolved set (rco.lang.jvm_testenv)
JVM_ENV = TestEnv(("cmd:java -version", "probe:java", "env:GRADLE_OPTS", "env:ORG_GRADLE_PROJECT_*",
                   "env:MAVEN_OPTS", "env:MAVEN_ARGS"),
                  ("gradle.lockfile",), probe=jvm_testenv.probe, projects=jvm_testenv.projects,
                  installed_probe=jvm_testenv.resolved)


# the SDK, the runtimes tests roll forward onto, the install DOTNET_ROOT names
# (probe:csharp), the variables that pick the runtime, the host environment and
# culture data, and the environment properties MSBuild reads (Configuration,
# Platform, TargetFramework, RuntimeIdentifier); a lock in every project, else
# the restored set (rco.lang.csharp.testenv)
CSHARP_ENV = TestEnv(("cmd:dotnet --version", "cmd:dotnet --list-runtimes", "probe:csharp",
                      "env:DOTNET_ROLL_FORWARD", "env:DOTNET_ROLL_FORWARD_TO_PRERELEASE",
                      "env:DOTNET_ENVIRONMENT", "env:ASPNETCORE_ENVIRONMENT",
                      "env:DOTNET_SYSTEM_GLOBALIZATION_INVARIANT",
                      "env:DOTNET_SYSTEM_GLOBALIZATION_PREDEFINED_CULTURES_ONLY", "env:Configuration",
                      "env:Platform", "env:TargetFramework", "env:RuntimeIdentifier"),
                     ("packages.lock.json",), probe=csharp_testenv.probe, projects=csharp_testenv.projects,
                     installed_probe=csharp_testenv.resolved)


# go env reads the variables and the user's go env file (go env -w); a name an
# older release does not know prints an empty line. GODEBUG is not a go env name.
GO_RUNTIME = ("cmd:go version",
              "cmd:go env GOOS GOARCH GOAMD64 GOARM64 GOARM GO386 CGO_ENABLED CGO_CFLAGS CGO_CPPFLAGS "
              "CGO_CXXFLAGS CGO_FFLAGS CGO_LDFLAGS GOFLAGS GOEXPERIMENT GOFIPS140 CC CXX",
              "env:GODEBUG", "env:GOWORK")


# rustc and what cargo hands it: the rustc and rustdoc flags, the target and
# compiler, wrappers, the toolchain pick, per-target settings, profiles,
# unstable flags, and cargo's config files outside the tree (probe:rust).
RUST_RUNTIME = ("cmd:rustc -vV", "env:RUSTFLAGS", "env:CARGO_ENCODED_RUSTFLAGS", "env:CARGO_BUILD_RUSTFLAGS",
                "env:RUSTDOCFLAGS", "env:CARGO_ENCODED_RUSTDOCFLAGS", "env:CARGO_BUILD_RUSTDOCFLAGS",
                "env:CARGO_BUILD_TARGET", "env:CARGO_BUILD_RUSTC", "env:CARGO_BUILD_RUSTC_WRAPPER",
                "env:CARGO_BUILD_RUSTC_WORKSPACE_WRAPPER", "env:RUSTC", "env:RUSTC_WRAPPER",
                "env:RUSTC_WORKSPACE_WRAPPER", "env:RUSTC_BOOTSTRAP", "env:RUSTUP_TOOLCHAIN",
                "env:CARGO_TARGET_*_*", "env:CARGO_PROFILE_*", "env:CARGO_UNSTABLE_*", "probe:rust")


COBOL_ENV = TestEnv(("cmd:cobc --version", "env:COB_COPY_DIR", "env:COBCPY", "env:COB_LIBRARY_PATH",
                     "env:COB_CFLAGS", "env:COB_LDFLAGS", "env:COB_LIBS", "env:COB_CONFIG_DIR",
                     "env:COB_PRE_LOAD"))


# JS/TS declaration shapes for the call graph; Vue, Svelte and Astro components share them
JS_DECLS = (r"function\s*\*?\s*{n}\s*[(<]",
            r"\b{n}\s*=\s*(?:async\s+)?(?:function\b|\(|[A-Za-z_$][\w$]*\s*=>)",
            r"^[ \t]*(?:(?:static|async|get|set|public|readonly|override)\s+)*{n}\s*[(<]")


# the compilers on PATH and the variables a build reads for its flags, include and
# library search paths; a conan or vcpkg lock in the tree keys the libraries, else the
# installed libraries are not detected and a pass record never skips (card 1368)
C_ENV = TestEnv(("cmd:cc --version", "cmd:c++ --version", "env:CC", "env:CXX", "env:CFLAGS", "env:CXXFLAGS",
                 "env:CPPFLAGS", "env:LDFLAGS", "env:CPATH", "env:C_INCLUDE_PATH", "env:CPLUS_INCLUDE_PATH",
                 "env:LIBRARY_PATH", "env:LD_LIBRARY_PATH", "env:PKG_CONFIG_PATH", "env:CMAKE_BUILD_TYPE",
                 "env:CMAKE_GENERATOR", "env:CMAKE_TOOLCHAIN_FILE", "env:CMAKE_PREFIX_PATH",
                 "env:PKG_CONFIG_LIBDIR", "env:DEVELOPER_DIR", "env:SDKROOT", "probe:c"),
                ("conan.lock", "vcpkg-lock.json"), probe=c_testenv.probe)
