"""Per-language OS signals for `rco tests --os` (card 1618).

Each language names the text patterns that make a file OS-dependent:

- sensitive: the file uses an API whose behavior differs by OS (process
  spawn, sockets, file modes, links, platform checks). A test that uses one
  itself, or reaches a test-side file that does, is OS-sensitive.
- only: the file is built or run on some OS only (a build tag, a cfg
  attribute, a pytest marker, a skipif on the platform). The value is the
  OS set it runs on.

The engine (rco.ci.os_select) knows no language: it asks the registry for a
path's language and reads these tables. Universal signals (file name
conventions and the `rco:os=` annotation) live in the engine.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

LINUX, WINDOWS, MACOS = "linux", "windows", "macos"
ALL = frozenset((LINUX, WINDOWS, MACOS))
UNIX = frozenset((LINUX, MACOS))


@dataclass(frozen=True)
class OsSignals:
    sensitive: tuple[str, ...] = ()  # regexes: a match makes the file OS-sensitive
    only: tuple[tuple[str, frozenset[str]], ...] = ()  # (regex, OS set the file runs on)


PY = OsSignals(
    sensitive=(
        r"^\s*(?:import|from)\s+(?:subprocess|socket|fcntl|msvcrt|winreg|_winapi|termios|pty|pwd|grp|"
        r"resource|signal|ctypes|multiprocessing)\b",
        r"\bos\.(?:symlink|link|readlink|chmod|chown|lchmod|mkfifo|mknod|fork|forkpty|kill|killpg|"
        r"replace|rename|statvfs|startfile|getuid|geteuid|setsid|setpgrp)\s*\(",
        r"^\s*from\s+os\s+import\s+[^\n]*\b(?:symlink|link|readlink|chmod|chown|mkfifo|fork|kill|replace)\b",
        r"\bsys\.platform\b",
        r"\bos\.name\b",
        r"\bplatform\.(?:system|platform|win32_ver|mac_ver|uname|machine)\s*\(",
        r"\bshutil\.which\s*\(",
        r"\.(?:symlink_to|hardlink_to|readlink|chmod|lchmod)\s*\(",
    ),
    only=(
        (r"pytest\.mark\.windows(?:_only)?\b", frozenset((WINDOWS,))),
        (r"pytest\.mark\.(?:macos|darwin)(?:_only)?\b", frozenset((MACOS,))),
        (r"pytest\.mark\.linux(?:_only)?\b", frozenset((LINUX,))),
        (r"pytest\.mark\.unix(?:_only)?\b", UNIX),
        # skipif(sys.platform == "win32"): skipped on Windows, so it runs elsewhere
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?(?:sys\.platform|platform\.system\(\))\s*==\s*['\"](?:win32|Windows)['\"]", UNIX),
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?(?:sys\.platform|platform\.system\(\))\s*!=\s*['\"](?:win32|Windows)['\"]",
         frozenset((WINDOWS,))),
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?sys\.platform\s*==\s*['\"]darwin['\"]", frozenset((LINUX, WINDOWS))),
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?sys\.platform\s*!=\s*['\"]darwin['\"]", frozenset((MACOS,))),
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?sys\.platform\s*==\s*['\"]linux['\"]", frozenset((WINDOWS, MACOS))),
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?sys\.platform\s*!=\s*['\"]linux['\"]", frozenset((LINUX,))),
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?os\.name\s*==\s*['\"]nt['\"]", UNIX),
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?os\.name\s*!=\s*['\"]nt['\"]", frozenset((WINDOWS,))),
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?os\.name\s*==\s*['\"]posix['\"]", frozenset((WINDOWS,))),
        (r"^pytestmark\s*=[^\n]*?skipif\([^\n]*?os\.name\s*!=\s*['\"]posix['\"]", UNIX),
    ),
)

JS = OsSignals(
    sensitive=(
        r"['\"](?:node:)?child_process['\"]",
        r"\bprocess\.platform\b",
        r"\bos\.platform\s*\(",
        r"\b(?:fs\.)?(?:promises\.)?(?:symlink|chmod|lchmod|link)(?:Sync)?\s*\(",
        r"['\"](?:node:)?(?:net|dgram)['\"]",
    ),
)

GO = OsSignals(
    sensitive=(
        r"\"os/exec\"",
        r"\"syscall\"",
        r"\"golang\.org/x/sys/\w+\"",
        r"\bruntime\.GOOS\b",
        r"\bos\.(?:\x53ymlink|\x4cink|\x52eadlink|\x43hmod|\x43hown|\x4cchown)\s*\(",
    ),
)

RUST = OsSignals(
    sensitive=(
        r"\bstd::process\b|\bprocess::Command\b",
        r"\bstd::os::(?:unix|windows|linux|macos)\b",
        r"\bstd::os::unix::fs::symlink\b",
        r"\bstd::fs::(?:soft_link|hard_link|set_permissions)\s*\(",
        r"\bcfg!\s*\(\s*(?:unix|windows|target_os)",
    ),
    only=(
        (r"#!?\[cfg\(\s*(?:windows|target_os\s*=\s*\"windows\")\s*\)\]", frozenset((WINDOWS,))),
        (r"#!?\[cfg\(\s*(?:target_os\s*=\s*\"macos\"|target_vendor\s*=\s*\"apple\")\s*\)\]",
         frozenset((MACOS,))),
        (r"#!?\[cfg\(\s*target_os\s*=\s*\"linux\"\s*\)\]", frozenset((LINUX,))),
        (r"#!?\[cfg\(\s*unix\s*\)\]", UNIX),
        (r"#!?\[cfg\(\s*not\(\s*windows\s*\)\s*\)\]", UNIX),
        (r"#!?\[cfg\(\s*not\(\s*unix\s*\)\s*\)\]", frozenset((WINDOWS,))),
    ),
)

C = OsSignals(
    sensitive=(
        r"#\s*include\s*[<\"](?:unistd\.h|windows\.h|sys/socket\.h|sys/stat\.h|fcntl\.h|pthread\.h|"
        r"process\.h|io\.h|direct\.h)[>\"]",
        r"\b(?:fork|symlink|chmod|CreateProcess[AW]?|_WIN32|__APPLE__|__linux__)\b",
    ),
    only=(
        (r"^\s*#\s*ifn?def\s+_WIN32\b", UNIX),  # refined below by _c_only: ifndef means unix
    ),
)

JVM = OsSignals(
    sensitive=(
        r"\bProcessBuilder\b|\bRuntime\.getRuntime\(\)\.exec\b",
        r"\"os\.name\"",
        r"\b(?:OperatingSystem|OS)\.is(?:Windows|\x4dac|Linux)\w*\s*\(",
        r"\bFiles\.(?:createSymbolicLink|readSymbolicLink|setPosixFilePermissions)\b",
        r"\bPosixFilePermissions\b",
    ),
)

RUBY = OsSignals(
    sensitive=(
        r"\bGem\.win_platform\?",
        r"\bRbConfig::CONFIG\s*\[\s*['\"]host_os['\"]",
        r"\bFile\.(?:symlink|chmod|chown|readlink)\b",
        r"\b(?:Process\.fork|IO\.popen|Open3)\b",
        r"^\s*require\s+['\"](?:socket|pty|etc|fiddle)['\"]",
    ),
)

PHP = OsSignals(
    sensitive=(
        r"\bPHP_OS(?:_FAMILY)?\b",
        r"\b(?:symlink|chmod|chown|exec|shell_exec|proc_open|popen)\s*\(",
        r"\bDIRECTORY_SEPARATOR\b",
    ),
)

SWIFT = OsSignals(
    sensitive=(
        r"\bProcess\s*\(",
        r"#if\s+os\(",
        r"\bFileManager\.default\.(?:createSymbolicLink|destinationOfSymbolicLink)",
    ),
    only=(
        (r"#if\s+os\(\s*macOS\s*\)", frozenset((MACOS,))),
        (r"#if\s+os\(\s*Linux\s*\)", frozenset((LINUX,))),
        (r"#if\s+os\(\s*Windows\s*\)", frozenset((WINDOWS,))),
    ),
)

SH = OsSignals(
    sensitive=(
        r"\buname\b",
        r"\bOSTYPE\b",
        r"\b(?:ln\s+-s|chmod|mkfifo)\b",
        r"\bcygpath\b|\b(?:MINGW|MSYS|CYGWIN)\b",
    ),
)

BY_LANG: dict[str, OsSignals] = {
    "python": PY, "pyi": PY,
    "js": JS, "sfc": JS,
    "go": GO,
    "rust": RUST,
    "c": C,
    "java": JVM, "kotlin": JVM, "csharp": JVM,
    "ruby": RUBY,
    "php": PHP,
    "swift": SWIFT,
    "sh": SH,
}

_GO_BUILD = re.compile(r"^(?://go:build|//\s*\+build)\s+(.+)$", re.M)
_GO_OS = {"linux": frozenset((LINUX,)), "windows": frozenset((WINDOWS,)),
          "darwin": frozenset((MACOS,)), "unix": UNIX}


def _go_only(text: str) -> list[tuple[frozenset[str], str]]:
    """Go build constraints that name an OS: `//go:build windows`, `//go:build unix`,
    `//go:build !windows`, `// +build linux darwin`. A constraint with || or several
    OS names is the union; `!` of one OS is every other OS."""
    out = []
    for m in _GO_BUILD.finditer(text):
        expr = m.group(1).split("//")[0]
        names = re.findall(r"(!?)\b(linux|windows|darwin|unix)\b", expr)
        if not names:
            continue
        sets = []
        for neg, name in names:
            s = _GO_OS[name]
            sets.append(ALL - s if neg else s)
        if "||" in expr or "," in expr:
            got = frozenset().union(*sets)
        else:
            got = ALL.intersection(*sets)
        if got != ALL:
            out.append((got, m.group(0).strip()))
    return out


def _c_only(text: str) -> list[tuple[frozenset[str], str]]:
    """A C/C++ file whose top-level guard is an OS macro and that has no #else."""
    out = []
    if "#else" in text or "#elif" in text:
        return out
    for m in re.finditer(r"^\s*#\s*(ifdef|ifndef|if)\s+(!?)\s*(?:defined\s*\(?\s*)?(_WIN32|_WIN64|__APPLE__|__linux__)\b",
                         text, re.M):
        kind, neg, macro = m.groups()
        positive = (kind != "ifndef") and not neg
        s = {"_WIN32": frozenset((WINDOWS,)), "_WIN64": frozenset((WINDOWS,)),
             "__APPLE__": frozenset((MACOS,)), "__linux__": frozenset((LINUX,))}[macro]
        out.append((s if positive else ALL - s, m.group(0).strip()))
    return out


def scan(lang: str, text: str) -> tuple[list[str], list[tuple[frozenset[str], str]]]:
    """(OS-sensitive reasons, [(OS set, only reason)]) of one file of language lang."""
    sig = BY_LANG.get(lang)
    if sig is None:
        return [], []
    sens = []
    for rx in sig.sensitive:
        m = re.search(rx, text, re.M)
        if m:
            sens.append(" ".join(m.group(0).split()))
    only = []
    for rx, oses in sig.only:
        if lang == "c":
            break
        m = re.search(rx, text, re.M)
        if m:
            only.append((oses, " ".join(m.group(0).split())))
    if lang == "go":
        only += _go_only(text)
    elif lang == "c":
        only += _c_only(text)
    if lang in ("python", "pyi") and re.search(r"pytest\.mark\.os_sensitive\b", text):
        sens.append("pytest.mark.os_sensitive")
    return sens, only
