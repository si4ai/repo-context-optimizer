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
    # regexes: a program spawn without a shell. A test that only spawns a program (git for a
    # fixture repo, the CLI under test) behaves the same on every OS the spawn works on, so
    # it is OS-sensitive only weakly: the smoke set covers it, and a change to an OS-boundary
    # file widens to it (card 1625). A spawn through a shell is a sensitive signal above.
    spawn: tuple[str, ...] = ()


PY = OsSignals(
    sensitive=(
        r"^\s*(?:import|from)\s+(?:socket|fcntl|msvcrt|winreg|_winapi|termios|pty|pwd|grp|"
        r"resource|signal|ctypes|multiprocessing)\b",
        r"\bos\.(?:symlink|link|readlink|chmod|chown|lchmod|mkfifo|mknod|fork|forkpty|kill|killpg|"
        r"replace|rename|statvfs|startfile|getuid|geteuid|setsid|setpgrp)\s*\(",
        r"^\s*from\s+os\s+import\s+[^\n]*\b(?:symlink|link|readlink|chmod|chown|mkfifo|fork|kill|replace)\b",
        r"\bsys\.platform\b",
        r"\bos\.name\b",
        r"\bplatform\.(?:system|platform|win32_ver|mac_ver|uname|machine)\s*\(",
        r"\bshutil\.which\s*\(",
        r"\.(?:symlink_to|hardlink_to|readlink|chmod|lchmod)\s*\(",
        r"\bshell\s*=\s*True\b",
        r"\bos\.(?:linesep|altsep)\b",
        r"\b(?:ntpath|PureWindowsPath|WindowsPath)\b",
    ),
    spawn=(r"^\s*(?:import|from)\s+subprocess\b",),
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

_PLATFORM = {"win32": frozenset((WINDOWS,)), "darwin": frozenset((MACOS,)), "linux": frozenset((LINUX,))}


def _js_guards() -> tuple[tuple[str, frozenset[str]], ...]:
    """A suite that runs or skips on one process.platform: `describe.runIf(process.platform === "win32")`,
    `describe.skipIf(process.platform !== "linux")` (vitest; the same on `describe.each`-free suites).
    Only a describe at the start of a line counts, so a test-level guard never narrows the file."""
    out = []
    for call in ("runIf", "skipIf"):
        for op in ("===", "!=="):
            for name, oses in _PLATFORM.items():
                runs = oses if op == "===" else ALL - oses
                out.append((rf"^(?:describe|suite)\.{call}\(\s*process\.platform\s*{op}\s*['\"]{name}['\"]\s*\)",
                            runs if call == "runIf" else ALL - runs))
    return tuple(out)


JS = OsSignals(
    sensitive=(
        r"\bshell\s*:\s*true\b",
        r"\bprocess\.platform\b",
        r"\bos\.platform\s*\(",
        r"\b(?:fs\.)?(?:promises\.)?(?:symlink|chmod|lchmod|link)(?:Sync)?\s*\(",
        r"['\"](?:node:)?(?:net|dgram)['\"]",
        r"\b(?:describe|it|test|suite)\.(?:runIf|skipIf)\(\s*process\.platform\b",
    ),
    spawn=(r"['\"](?:node:)?child_process['\"]",),
    only=_js_guards(),
)

GO = OsSignals(
    sensitive=(
        r"\"syscall\"",
        r"\"golang\.org/x/sys/\w+\"",
        r"\bruntime\.GOOS\b",
        r"\bos\.(?:\x53ymlink|\x4cink|\x52eadlink|\x43hmod|\x43hown|\x4cchown)\s*\(",
    ),
    spawn=(r"\"os/exec\"",),
)

RUST = OsSignals(
    sensitive=(
        r"\bstd::os::(?:unix|windows|linux|macos)\b",
        r"\bstd::os::unix::fs::symlink\b",
        r"\bstd::fs::(?:soft_link|hard_link|set_permissions)\s*\(",
        r"\bcfg!\s*\(\s*(?:unix|windows|target_os)",
    ),
    spawn=(r"\bstd::process\b|\bprocess::Command\b",),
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
        r"\"os\.name\"",
        r"\b(?:OperatingSystem|OS)\.is(?:Windows|\x4dac|Linux)\w*\s*\(",
        r"\bFiles\.(?:createSymbolicLink|readSymbolicLink|setPosixFilePermissions)\b",
        r"\bPosixFilePermissions\b",
        r"@(?:[Ee]nabled|[Dd]isabled)OnOs\b",
        r"\b(?:[Aa]ssumptions\.)?assume(?:True|False)\s*\([^\n]*(?:OperatingSystem|OS\.|os\.name|isWindows|isLinux|isMac)",
    ),
    spawn=(r"\bProcessBuilder\b|\bRuntime\.getRuntime\(\)\.exec\b",),
)

_CS_CLASS = (r"\s*(?:\[[^\]]*\]\s*)*(?:(?:public|internal|private|protected|static|sealed|abstract|partial|unsafe)\s+)*"
             r"(?:class|struct|record)\b")  # an attribute counts for the file only when it sits on a class

CSHARP = OsSignals(
    sensitive=(
        r"\bOperatingSystem\.Is(?:Windows|Linux|\x4dacOS|FreeBSD|[Aa]ndroid|IOS|[Bb]rowser)\s*\(",
        r"\bRuntimeInformation\.IsOSPlatform\s*\(|\bOSPlatform\.(?:Windows|Linux|OSX)\b",
        r"\[\s*(?:SkipOnPlatform|PlatformSpecific|SupportedOSPlatform|UnsupportedOSPlatform)\b",
        r"\bEnvironment\.OSVersion\b|\bFile\.(?:CreateSymbolicLink|SetUnixFileMode)\s*\(",
    ),
    spawn=(r"\bProcess\.Start\s*\(|\bnew\s+ProcessStartInfo\b",),
    only=tuple((attr + _CS_CLASS, oses) for attr, oses in (
        (r"\[\s*SupportedOSPlatform\(\s*\"windows[\d.]*\"\s*\)\s*\]", frozenset((WINDOWS,))),
        (r"\[\s*SupportedOSPlatform\(\s*\"linux\"\s*\)\s*\]", frozenset((LINUX,))),
        (r"\[\s*SupportedOSPlatform\(\s*\"(?:macos|osx)[\d.]*\"\s*\)\s*\]", frozenset((MACOS,))),
        (r"\[\s*PlatformSpecific\(\s*TestPlatforms\.Windows\s*\)\s*\]", frozenset((WINDOWS,))),
        (r"\[\s*PlatformSpecific\(\s*TestPlatforms\.Linux\s*\)\s*\]", frozenset((LINUX,))),
        (r"\[\s*PlatformSpecific\(\s*TestPlatforms\.OSX\s*\)\s*\]", frozenset((MACOS,))),
        (r"\[\s*PlatformSpecific\(\s*TestPlatforms\.AnyUnix\s*\)\s*\]", UNIX),
        (r"\[\s*SkipOnPlatform\(\s*TestPlatforms\.Windows\s*,[^\]]*\]", UNIX),
        (r"\[\s*SkipOnPlatform\(\s*TestPlatforms\.Linux\s*,[^\]]*\]", frozenset((WINDOWS, MACOS))),
        (r"\[\s*SkipOnPlatform\(\s*TestPlatforms\.OSX\s*,[^\]]*\]", frozenset((LINUX, WINDOWS))),
        (r"\[\s*SkipOnPlatform\(\s*TestPlatforms\.AnyUnix\s*,[^\]]*\]", frozenset((WINDOWS,))),
    )),
)

_JUNIT_OS = {"WINDOWS": frozenset((WINDOWS,)), "LINUX": frozenset((LINUX,)), "MAC": frozenset((MACOS,))}
_JVM_CLASS_ONOS = re.compile(
    r"@(?P<kind>[Ee]nabled|[Dd]isabled)OnOs\s*\((?P<args>[^)]*)\)"
    r"(?:\s*@\w+(?:\([^)]*\))?)*\s*(?:(?:public|final|abstract|internal|open|private|protected)\s+)*"
    r"(?:class|object)\b")


def _jvm_only(text: str) -> list[tuple[frozenset[str], str]]:
    """A JUnit `@EnabledOnOs(OS.LINUX)` or `@DisabledOnOs(OS.WINDOWS)` on a class, Java or Kotlin: the
    named systems run it, or every other one does. A method-level one narrows nothing here. A name that is
    none of WINDOWS, LINUX and MAC (AIX, OTHER) is not read, so the annotation adds no limit."""
    out = []
    for m in _JVM_CLASS_ONOS.finditer(text):
        names = re.findall(r"\b(WINDOWS|LINUX|MAC)\b", m.group("args"))
        if not names or re.search(r"\b(?:AIX|SOLARIS|FREEBSD|OPENBSD|OTHER)\b", m.group("args")):
            continue
        named = frozenset().union(*(_JUNIT_OS[n] for n in names))
        out.append((named if m.group("kind").lower() == "enabled" else ALL - named, " ".join(m.group(0).split())[:80]))
    return out


def _ruby_guards() -> tuple[tuple[str, frozenset[str]], ...]:
    """A file that skips itself on one system at its top level (column 0): `skip "x" if Gem.win_platform?`,
    `return unless RUBY_PLATFORM =~ /darwin/`, and an RSpec `describe Foo, skip: Gem.win_platform?`."""
    out: list[tuple[str, frozenset[str]]] = []
    stop = r"^(?:skip|return|exit|abort)\b[^\n]*\b"
    win = r"Gem\.win_platform\?"
    out += [(rf"{stop}if\s+{win}", UNIX), (rf"{stop}unless\s+{win}", frozenset((WINDOWS,)))]
    for names, oses in ((r"(?:(?:mswin|mingw|cygwin|windows)\|?)+", frozenset((WINDOWS,))),
                        (r"darwin", frozenset((MACOS,))), (r"linux", frozenset((LINUX,)))):
        cond = rf"RUBY_PLATFORM\s*=~\s*/\(?{names}\)?/"
        out += [(rf"{stop}if\s+{cond}", ALL - oses), (rf"{stop}unless\s+{cond}", oses)]
    meta = r"^(?:RSpec\.)?(?:describe|context)\b[^\n]*,\s*"
    out += [(rf"{meta}(?:skip|unless):\s*{win}", UNIX), (rf"{meta}if:\s*{win}", frozenset((WINDOWS,)))]
    return tuple(out)


RUBY = OsSignals(
    sensitive=(
        r"\bGem\.win_platform\?",
        r"\bRUBY_PLATFORM\b",
        r"\bRbConfig::CONFIG\s*\[\s*['\"]host_os['\"]",
        r"\bFile\.(?:symlink|chmod|chown|readlink)\b",
        r"\bProcess\.fork\b",
        r"^\s*require\s+['\"](?:socket|pty|etc|fiddle)['\"]",
    ),
    spawn=(r"\b(?:IO\.popen|Open3)\b",),
    only=_ruby_guards(),
)

PHP = OsSignals(
    sensitive=(
        r"\bPHP_OS(?:_FAMILY)?\b",
        r"\b(?:symlink|chmod|chown|exec|shell_exec|proc_open|popen)\s*\(",
        r"\bDIRECTORY_SEPARATOR\b",
        r"\bRequiresOperatingSystem(?:[Ff]amily)?\b|@requires\s+OS(?:FAMILY)?\b",
    ),
)

_PHP_OS = {"Windows": frozenset((WINDOWS,)), "Linux": frozenset((LINUX,)), "Darwin": frozenset((MACOS,))}
_PHP_CLASS = r"(?:\s*#\[[^\]]*\])*\s*(?:(?:final|abstract|readonly)\s+)*class\b"
_PHP_REQUIRES = (
    re.compile(r"#\[\s*RequiresOperatingSystem(?:[Ff]amily)?\(\s*['\"](?P<os>[A-Za-z]+)['\"]\s*\)\s*\]" + _PHP_CLASS),
    re.compile(r"@requires\s+OS(?:FAMILY)?\s+(?P<os>[A-Za-z]+)[ \t]*\n(?:[ \t]*\*[^\n]*\n)*?[ \t]*\*/" + _PHP_CLASS),
)
_PHP_SETUP_SKIP = re.compile(
    r"function\s+(?:setUp|setUpBeforeClass)\s*\([^)]*\)\s*(?::\s*\w+\s*)?\{\s*"
    r"if\s*\(\s*PHP_OS_FAMILY\s*(?P<op>===|!==|==|!=)\s*['\"](?P<os>Windows|Linux|[Dd]arwin)['\"]\s*\)\s*\{?\s*"
    r"(?:\$this->|self::|static::)markTestSkipped\b")


def _php_only(text: str) -> list[tuple[frozenset[str], str]]:
    """A PHPUnit class that names its system: `#[RequiresOperatingSystemFamily('Linux')]` or
    `@requires OS Linux` on the class, or a `setUp` whose first statement skips on `PHP_OS_FAMILY`.
    A method-level requirement narrows nothing here."""
    out = []
    for rx in _PHP_REQUIRES:
        for m in rx.finditer(text):
            if m.group("os") in _PHP_OS:
                out.append((_PHP_OS[m.group("os")], " ".join(m.group(0).split())[:80]))
    for m in _PHP_SETUP_SKIP.finditer(text):
        named = _PHP_OS[m.group("os")]
        out.append((ALL - named if m.group("op") in ("===", "==") else named, " ".join(m.group(0).split())[:80]))
    return out

SWIFT = OsSignals(
    sensitive=(
        r"#if\s+os\(",
        r"\bFileManager\.default\.(?:createSymbolicLink|destinationOfSymbolicLink)",
    ),
    spawn=(r"\bProcess\s*\(",),
    only=(
        (r"#if\s+os\(\s*macOS\s*\)", frozenset((MACOS,))),
        (r"#if\s+os\(\s*Linux\s*\)", frozenset((LINUX,))),
        (r"#if\s+os\(\s*Windows\s*\)", frozenset((WINDOWS,))),
    ),
)

_SH_OS = {"linux": frozenset((LINUX,)), "darwin": frozenset((MACOS,)), "msys": frozenset((WINDOWS,)),
          "cygwin": frozenset((WINDOWS,)), "iswindows": frozenset((WINDOWS,)), "islinux": frozenset((LINUX,)),
          "ismacos": frozenset((MACOS,))}
_SH_GUARDS = (
    re.compile(r"^(?:if\s+)?\[\[?\s+\"?\$\(\s*uname(?:\s+-s)?\s*\)\"?\s*(?P<op>==?|!=)\s*\"?(?P<os>Linux|Darwin)\"?\s*\]\]?"
               r"\s*(?P<join>&&|\|\||;\s*then)\s*(?:exit|return)\b", re.M),
    re.compile(r"^(?:if\s+)?\[\[\s+\"?\$OSTYPE\"?\s*(?P<op>==?|!=)\s*\"?(?P<os>darwin|linux|msys|cygwin)[\w*.-]*\"?\s*\]\]"
               r"\s*(?P<join>&&|\|\||;\s*then)\s*(?:exit|return)\b", re.M),
    re.compile(r"^if\s*\(\s*(?P<neg>-not\s+|!\s*)?\$(?P<os>IsWindows|IsLinux|IsMacOS)\s*\)\s*\{\s*(?:exit|return)\b", re.M | re.I),
)


def _sh_only(text: str) -> list[tuple[frozenset[str], str]]:
    """A script that stops at its top level (column 0) on the wrong system: `[ "$(uname)" != Linux ] && exit 0`,
    `[[ $OSTYPE == darwin* ]] || exit`, `if (-not $IsWindows) { exit }`. The system the guard tests is where
    its condition is true; `&&` and `then` exit when it is, `||` exits when it is not."""
    out = []
    for rx in _SH_GUARDS:
        for m in rx.finditer(text):
            named = _SH_OS[m.group("os").lower()]
            gd = m.groupdict()
            true_on = ALL - named if (gd.get("op") == "!=" or gd.get("neg")) else named
            runs = true_on if gd.get("join") == "||" else ALL - true_on
            out.append((runs, " ".join(m.group(0).split())[:80]))
    return out


SH = OsSignals(
    sensitive=(
        r"\buname\b",
        r"\bOSTYPE\b",
        r"\$Is(?:Windows|Linux|\x4dacOS)\b",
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
    "java": JVM, "kotlin": JVM, "csharp": CSHARP,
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


def scan_spawn(lang: str, text: str) -> list[str]:
    """The reasons a file of language lang spawns a program without a shell (a weak OS signal)."""
    sig = BY_LANG.get(lang)
    out = []
    for rx in (sig.spawn if sig else ()):
        m = re.search(rx, text, re.M)
        if m:
            out.append(" ".join(m.group(0).split()))
    return out



_PY_DECORATED_TEST = re.compile(
    r"(?m)^(?P<decs>(?:[ \t]*@[^\n]+\n)+)[ \t]*(?:async[ \t]+)?def[ \t]+(?P<name>test_\w+)\s*\(")
_PY_PLAIN_TEST = re.compile(r"(?m)^[ \t]*(?:async[ \t]+)?def[ \t]+(?P<name>test_\w+)\s*\(")
_PY_SKIPIF_OS: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = tuple(
    (re.compile(rx), oses) for rx, oses in (
        (r"skipif\([^\n]*?(?:sys\.platform|platform\.system\(\))\s*==\s*['\"](?:win32|Windows)['\"]", UNIX),
        (r"skipif\([^\n]*?(?:sys\.platform|platform\.system\(\))\s*!=\s*['\"](?:win32|Windows)['\"]", frozenset((WINDOWS,))),
        (r"skipif\([^\n]*?sys\.platform\s*==\s*['\"]darwin['\"]", frozenset((LINUX, WINDOWS))),
        (r"skipif\([^\n]*?sys\.platform\s*!=\s*['\"]darwin['\"]", frozenset((MACOS,))),
        (r"skipif\([^\n]*?sys\.platform\s*==\s*['\"]linux['\"]", frozenset((WINDOWS, MACOS))),
        (r"skipif\([^\n]*?sys\.platform\s*!=\s*['\"]linux['\"]", frozenset((LINUX,))),
        (r"skipif\([^\n]*?os\.name\s*==\s*['\"]nt['\"]", UNIX),
        (r"skipif\([^\n]*?os\.name\s*!=\s*['\"]nt['\"]", frozenset((WINDOWS,))),
        (r"skipif\([^\n]*?os\.name\s*==\s*['\"]posix['\"]", frozenset((WINDOWS,))),
        (r"skipif\([^\n]*?os\.name\s*!=\s*['\"]posix['\"]", UNIX),
    )
)
_JVM_TEST_METHOD = re.compile(
    r"(?m)(?P<decs>(?:^[ \t]*@[^\n]+\n)+)[ \t]*(?:(?:public|private|protected|internal|open|final|suspend)[ \t]+)*(?:void|fun\b|\w+[ \t]+)\s*\w+\s*\(")
_JVM_ONOS_ANY = re.compile(r"@(?P<kind>[Ee]nabled|[Dd]isabled)OnOs\s*\((?P<args>[^)]*)\)")
_CS_TEST_METHOD = re.compile(
    r"(?m)(?P<decs>(?:^[ \t]*\[[^\]]+\]\s*\n)+)[ \t]*(?:(?:public|private|protected|internal|static|async|virtual|override)[ \t]+)*[\w<>?]+\s+\w+\s*\(")
_CS_METHOD_OS: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = tuple(
    (re.compile(rx), oses) for rx, oses in (
        (r"\[\s*SupportedOSPlatform\(\s*\"windows[\d.]*\"\s*\)\s*\]", frozenset((WINDOWS,))),
        (r"\[\s*SupportedOSPlatform\(\s*\"linux\"\s*\)\s*\]", frozenset((LINUX,))),
        (r"\[\s*SupportedOSPlatform\(\s*\"(?:macos|osx)[\d.]*\"\s*\)\s*\]", frozenset((MACOS,))),
        (r"\[\s*PlatformSpecific\(\s*TestPlatforms\.Windows\s*\)\s*\]", frozenset((WINDOWS,))),
        (r"\[\s*PlatformSpecific\(\s*TestPlatforms\.Linux\s*\)\s*\]", frozenset((LINUX,))),
        (r"\[\s*PlatformSpecific\(\s*TestPlatforms\.OSX\s*\)\s*\]", frozenset((MACOS,))),
        (r"\[\s*PlatformSpecific\(\s*TestPlatforms\.AnyUnix\s*\)\s*\]", UNIX),
        (r"\[\s*SkipOnPlatform\(\s*TestPlatforms\.Windows\s*,[^\]]*\]", UNIX),
        (r"\[\s*SkipOnPlatform\(\s*TestPlatforms\.Linux\s*,[^\]]*\]", frozenset((WINDOWS, MACOS))),
        (r"\[\s*SkipOnPlatform\(\s*TestPlatforms\.OSX\s*,[^\]]*\]", frozenset((LINUX, WINDOWS))),
        (r"\[\s*SkipOnPlatform\(\s*TestPlatforms\.AnyUnix\s*,[^\]]*\]", frozenset((WINDOWS,))),
    )
)
_PHP_METHOD = re.compile(
    r"(?m)(?P<decs>(?:^[ \t]*(?:#\[[^\]]+\]|/\*\*[\s\S]*?\*/)[ \t]*\n)*)[ \t]*(?:public[ \t]+)?function[ \t]+(?P<name>\w+)\s*\(")
_PHP_METHOD_OS = (
    re.compile(r"#\[\s*RequiresOperatingSystemFamily\(\s*['\"](?P<os>Windows|Linux|[Dd]arwin)['\"]\s*\)\s*\]"),
    re.compile(r"#\[\s*RequiresOperatingSystem\(\s*['\"](?P<os>Windows|Linux|[Dd]arwin)['\"]\s*\)\s*\]"),
    re.compile(r"@requires\s+OS(?:FAMILY)?\s+(?P<os>Windows|Linux|[Dd]arwin|WINNT|WIN32)\b"),
)
_JS_TEST_CALL = re.compile(r"(?m)^[ \t]*(?:test|it)(?:\.(?P<mod>runIf|skipIf)\(\s*(?P<cond>[^)]+)\))?\s*\(")
_JS_PLAT = re.compile(r"process\.platform\s*(?P<op>===?|!==?)\s*['\"](?P<os>win32|darwin|linux)['\"]")
_JS_OS_MAP = {"win32": frozenset((WINDOWS,)), "darwin": frozenset((MACOS,)), "linux": frozenset((LINUX,))}
_RB_IT = re.compile(r"(?m)^[ \t]*it\b(?P<head>[^\n]*)")


def _method_only(lang: str, text: str) -> list[tuple[frozenset[str], str]]:
    """per-method OS restriction when every test method in the file carries an OS marker.

    precision-vs-recall tradeoff: recall-biased. We only restrict a file's OS set when
    every recognized test method in the file has a known OS restriction, and we take the
    union of those OS sets. If any test method is unmarked, the file stays unrestricted so
    no cross-platform test is ever dropped.
    """
    sets: list[frozenset[str]] = []
    label = ""
    if lang == "python":
        all_tests = [m.group("name") for m in _PY_PLAIN_TEST.finditer(text)]
        if not all_tests:
            return []
        marked: dict[str, frozenset[str]] = {}
        for m in _PY_DECORATED_TEST.finditer(text):
            decs = m.group("decs")
            for rx, oses in _PY_SKIPIF_OS:
                hit = rx.search(decs)
                if hit:
                    marked[m.group("name")] = oses
                    label = label or " ".join(hit.group(0).split())[:80]
                    break
        if len(marked) != len(all_tests):
            return []
        sets = list(marked.values())
    elif lang in ("java", "kotlin"):
        tests = [m for m in _JVM_TEST_METHOD.finditer(text)
                 if re.search(r"@(?:Test|ParameterizedTest|RepeatedTest)\b", m.group("decs"))]
        if not tests:
            return []
        for m in tests:
            om = _JVM_ONOS_ANY.search(m.group("decs"))
            if not om:
                return []
            names = re.findall(r"\b(WINDOWS|LINUX|MAC)\b", om.group("args"))
            if not names or re.search(r"\b(?:AIX|SOLARIS|FREEBSD|OPENBSD|OTHER)\b", om.group("args")):
                return []
            named = frozenset().union(*(_JUNIT_OS[n] for n in names))
            sets.append(named if om.group("kind").lower() == "enabled" else ALL - named)
            label = label or " ".join(om.group(0).split())[:80]
    elif lang == "csharp":
        tests = [m for m in _CS_TEST_METHOD.finditer(text)
                 if re.search(r"\[\s*(?:Fact|Theory|Test|TestMethod)\b", m.group("decs"))]
        if not tests:
            return []
        for m in tests:
            decs = m.group("decs")
            found = None
            for rx, oses in _CS_METHOD_OS:
                hit = rx.search(decs)
                if hit:
                    found = oses
                    label = label or " ".join(hit.group(0).split())[:80]
                    break
            if found is None:
                return []
            sets.append(found)
    elif lang == "php":
        tests = [m for m in _PHP_METHOD.finditer(text)
                 if m.group("name").startswith("test") or re.search(r"#\[\s*Test\b|@test\b", m.group("decs"))]
        if not tests:
            return []
        for m in tests:
            decs = m.group("decs")
            found = None
            for rx in _PHP_METHOD_OS:
                hit = rx.search(decs)
                if hit and hit.group("os") in _PHP_OS:
                    found = _PHP_OS[hit.group("os")]
                    label = label or " ".join(hit.group(0).split())[:80]
                    break
            if found is None:
                return []
            sets.append(found)
    elif lang in ("js", "sfc"):
        tests = list(_JS_TEST_CALL.finditer(text))
        if not tests:
            return []
        for m in tests:
            if not m.group("mod"):
                return []
            pm = _JS_PLAT.search(m.group("cond") or "")
            if not pm:
                return []
            named = _JS_OS_MAP[pm.group("os")]
            cond_true = named if pm.group("op").startswith("=") else ALL - named
            runs = cond_true if m.group("mod") == "runIf" else ALL - cond_true
            sets.append(runs)
            label = label or " ".join(m.group(0).split())[:80]
    elif lang == "ruby":
        tests = list(_RB_IT.finditer(text))
        if not tests:
            return []
        for m in tests:
            head = m.group("head")
            if re.search(r",\s*(?:skip|unless):\s*Gem\.win_platform\?", head):
                sets.append(UNIX)
                label = label or "it skip/unless Gem.win_platform?"
            elif re.search(r",\s*if:\s*Gem\.win_platform\?", head):
                sets.append(frozenset((WINDOWS,)))
                label = label or "it if Gem.win_platform?"
            else:
                return []
    else:
        return []
    union = frozenset().union(*sets)
    return [(union, f"all test methods: {label}")] if union != ALL else []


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
    elif lang in ("java", "kotlin"):
        only += _jvm_only(text)
    elif lang == "php":
        only += _php_only(text)
    elif lang == "sh":
        only += _sh_only(text)
    elif lang == "c":
        only += _c_only(text)
    if not only:
        only += _method_only(lang, text)
    if lang in ("python", "pyi") and re.search(r"pytest\.mark\.os_sensitive\b", text):
        sens.append("pytest.mark.os_sensitive")
    return sens, only
