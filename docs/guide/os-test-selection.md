# OS-dependent test selection: `rco tests --os`

Windows and macOS CI jobs usually rerun the whole suite, although most tests
are plain logic that gives the same result on every OS. `rco tests --os`
picks, for one target OS, only the tests that matter there. It works for
every language rco reads, not only Python.

## Commands

```sh
rco tests --os linux                 # every test at HEAD except Windows-only and macOS-only ones
rco tests --os windows --list        # OS-sensitive and Windows tests, one path per line
rco tests --os macos --format md --explain   # with the reason each test was kept
rco tests BASE HEAD --os windows --list      # the change's selection, intersected with the Windows set
pytest $(rco tests --os windows --list)
```

- `--os linux|windows|macos` alone reads every test file at HEAD. No diff is
  taken, so a feature branch gets the OS set of the whole suite.
- With `BASE`, `HEAD`, `--staged`, `--worktree` or `--passed`, the OS set is
  intersected with what `rco tests` selects for that change. When the change
  makes `rco tests` run every test (a changed `pyproject.toml`, for one), the
  result is every test of that OS.
- `--list` prints the selected test files (or the selected pytest node IDs
  when composed with a change), one per line, as without `--os`.
- `--explain` adds each test's reason to the Markdown report. JSON always
  carries `why`. `--explain` without `--os` is a usage error, and so is
  `--os` with `--record`.
- Output is JSON by default, like `rco tests`; `--format md` gives Markdown.

## What each target OS runs

| target | runs | leaves out |
|---|---|---|
| `linux` | OS-independent tests, OS-sensitive tests, Linux-only tests, unix tests | Windows-only and macOS-only tests |
| `windows` | OS-sensitive tests, Windows-only tests | OS-independent, Linux-only, macOS-only and unix tests |
| `macos` | OS-sensitive tests, macOS-only tests, unix tests | OS-independent, Linux-only and Windows-only tests |

Linux is the reference platform: it keeps every test that is not tied to
another OS, so a Linux job still covers the whole suite apart from tests
that can only run on Windows or macOS.

## How a test is classified

Each test file gets two facts.

1. **only**: the OS set it runs on, from a marker or convention on the test
   file itself. An explicit marker on the test file wins over every other
   signal.
2. **sensitive**: the test uses an API whose behavior differs by OS, or
   reaches a test-side file that does.

### Universal signals (any language)

- **File name conventions**: a file whose stem ends in `_windows`, `_win32`,
  `_darwin`, `_macos`, `_linux`, `_unix` or `_posix` (Go's
  `foo_windows_amd64.go` and `foo_windows_test.go` included) runs only on
  that OS; `_unix` and `_posix` mean Linux and macOS.
- **annotation**: a comment `rco:os=sensitive`, `rco:os=windows`,
  `rco:os=macos`, `rco:os=linux` or `rco:os=unix` anywhere in the file, in
  any comment syntax. Use it when a real OS bug is found and a regression
  test is added: mark that test, and the OS jobs pick it up.

### Per-language signals

The tables live in `src/rco/lang/os_signals.py`; the engine in
`src/rco/ci/os_select.py` names no language and asks the registry for each
path's language.

| language | OS-sensitive signals | only signals |
|---|---|---|
| Python | `import` of `subprocess`, `socket`, `fcntl`, `msvcrt`, `winreg`, `termios`, `pty`, `pwd`, `grp`, `resource`, `signal`, `ctypes`, `multiprocessing`; `os.symlink`, `os.link`, `os.readlink`, `os.chmod`, `os.chown`, `os.mkfifo`, `os.fork`, `os.kill`, `os.replace`, `os.rename`, `os.statvfs`; `sys.platform`; `os.name`; `platform.system()`; `shutil.which()`; `Path.symlink_to()`, `.chmod()`; a function-level `skipif` on the platform | `pytest.mark.windows_only`, `macos_only`, `linux_only`, `unix_only` (also without `_only`); a module-level `pytestmark = pytest.mark.skipif(...)` on `sys.platform` or `os.name` |
| JavaScript, TypeScript | `child_process`, `process.platform`, `os.platform()`, `fs.symlink`, `fs.chmod`, `fs.link`, `net`, `dgram`; a `runIf` or `skipIf` on `process.platform` | a `describe.runIf(...)` or `describe.skipIf(...)` at the start of a line that tests `process.platform` against `win32`, `darwin` or `linux`; file name, annotation |
| Go | `os/exec`, `syscall`, `golang.org/x/sys`, `runtime.GOOS`, Go `os` calls that create links or change file modes | `//go:build` and `// +build` lines naming `windows`, `darwin`, `linux`, `unix` (with `!`, `&&`, or `, `); file name suffixes |
| Rust | `std::process`, `process::Command`, `std::os::unix`, `std::os::windows`, `std::fs::soft_link`, `set_permissions`, `cfg!(unix)` | `#[cfg(windows)]`, `#[cfg(unix)]`, `#[cfg(target_os = "macos")]`, `#[cfg(not(windows))]` |
| C, C++ | `unistd.h`, `windows.h`, `sys/socket.h`, `fcntl.h`, `fork`, `symlink`, `_WIN32`, `__APPLE__`, `__linux__` | a top-level `#ifdef _WIN32`, `#ifndef __linux__` and the like, when the file has no `#else` |
| Java, Kotlin | `ProcessBuilder`, `Runtime.exec`, `"os.name"`, `OperatingSystem.IsWindows()`, `Files.createSymbolicLink`, `PosixFilePermissions`, `@EnabledOnOs`, `@DisabledOnOs` | `@EnabledOnOs` or `@DisabledOnOs` on a class naming `OS.WINDOWS`, `OS.LINUX` or `OS.MAC`; file name, annotation |
| C# | `OperatingSystem.IsWindows()`, `IsLinux()`, `IsMacOS()`, `RuntimeInformation.IsOSPlatform`, `Process.Start`, `ProcessStartInfo`, `[SkipOnPlatform]`, `[PlatformSpecific]`, `[SupportedOSPlatform]` | one of `[PlatformSpecific(TestPlatforms.Windows)]` (also `Linux`, `OSX`, `AnyUnix`), `[SkipOnPlatform(TestPlatforms.X, ...)]` or `[SupportedOSPlatform("windows")]` on a class; file name, annotation |
| Ruby | `Gem.win_platform?`, `RUBY_PLATFORM`, `RbConfig::CONFIG['host_os']`, `File.symlink`, `File.chmod`, `Process.fork`, `Open3`, `require 'socket'` | a top-level `skip`, `return`, `exit` or `abort` line with `if` or `unless` on `Gem.win_platform?` or on `RUBY_PLATFORM =~` a pattern that names one system; an RSpec top-level `describe` with `skip:`, `unless:` or `if: Gem.win_platform?`; file name, annotation |
| PHP | `PHP_OS`, `PHP_OS_FAMILY`, `symlink()`, `chmod()`, `proc_open()`, `DIRECTORY_SEPARATOR`, `@requires OS`, `RequiresOperatingSystem` | `#[RequiresOperatingSystemFamily('Linux')]` or `@requires OS Linux` on a class (`Windows`, `Linux`, `Darwin`); a `setUp` or `setUpBeforeClass` whose first statement skips on `PHP_OS_FAMILY`; file name, annotation |
| Swift | `Process()`, `#if os(`, `createSymbolicLink` | `#if os(macOS)`, `#if os(Linux)`, `#if os(Windows)` |
| Shell | `uname`, `$OSTYPE`, `$IsWindows`, `ln -s`, `chmod`, `mkfifo`, `cygpath` | a column-0 guard that stops the script on the wrong system: `[ "$(uname)" != Linux ] && exit`, `[[ "$OSTYPE" == darwin* ]] || exit`, `if (-not $IsWindows) { exit }`; file name, annotation |
| other languages | none of their own | file name, annotation |

A `skipif` on a single test function does not restrict its file: the other
tests in the file still run everywhere. It does make the file OS-sensitive.
The same holds in every language: a marker on one test method (a JUnit
`@EnabledOnOs`, a C# `[PlatformSpecific]`, a PHPUnit `@requires OS` or an
indented Ruby `skip`) only makes the file OS-sensitive; the file is limited
to a system only by a class-level or top-level marker listed above. When the
markers in one file name different systems, the file is OS-sensitive.

## Bounded propagation

OS-API use spreads only through test-side files: test files, test helpers,
and files under `tests/`, `test/` or `__tests__/`. A test is OS-sensitive
when it uses such an API itself, or when it imports (directly or through other
test-side files) a test-side file that does.

A `conftest.py` does not spread its signals to the tests under it. Its
fixtures run around many tests, and its own OS branches (a timeout watchdog,
a temp-dir choice) belong to the harness, not to the test. In `the-mill`, the
root `tests/conftest.py` imports `signal`, and spreading it would mark 661
more test files OS-sensitive.

Production code does not spread OS-API use. A library module that starts
`git` with `subprocess` is imported by nearly every test, and spreading it
would mark the whole suite. The one production signal that counts is a
production file built for some OS only (a `_windows` file name, a build
tag): the test-side files that import it directly are OS-sensitive.

Measured on this repository at `release/0.3.6` (289 test files rco knows,
fixture files under `tests/fixtures/` included): Linux 289, Windows 44,
macOS 44. On `the-mill` (776 test files): Linux 776, Windows 108, macOS 115
(7 unix-only files by module-level `pytestmark`). Spreading production OS-API use over the whole import graph would
select 225 of 254 Python test files for Windows.

## reasons

`why` in the JSON report, and `--explain` in Markdown, give one reason per
selected test:

- `os-independent`: plain logic, kept on Linux only.
- `os-sensitive: direct: import subprocess`: the test itself uses the API.
- `os-sensitive: imports tests/helpers.py (import socket)`: a test-side
  import chain.
- `windows-only (pytest.mark.windows_only)`, `unix (//go:build !windows)`,
  `macos-only (rco:os=macos)`: a marker, build tag, file name or annotation.

## CI use

```yaml
- run: pytest $(rco tests --os linux --list)
- run: pytest $(rco tests --os windows --list)
- run: pytest $(rco tests --os macos --list)
```

On a pull request, add the change to intersect:
`pytest $(rco tests BASE HEAD --os windows --list)`. Check `select` in the
JSON when the list may be empty: an empty list makes `pytest` run everything.

This repository's own CI uses `ci/run_selected_tests.py --os windows` in
`pytest_windows` (a release fold into `main` and a `v*` tag). `pytest_macos`
is dropped from the gate plan until it can run reliably on hosted macOS
runners, so no CI job runs `--os macos` for now. The runner reads the JSON report, runs only the
selected files, runs no tests when the list is empty, and falls back to the
whole suite only when `rco tests --os` fails. Measured on `release/0.3.8` at
`aef2872`: Windows 46 of 294 test files (966 of 2,720 collected tests),
macOS 46 of 294.

## Limits

- signals are static text matches. An OS check built at run time, or an API
  reached through a dynamic import, is not seen. Mark such a test with
  `rco:os=sensitive`.
- Selection is by test file. A file with one OS-sensitive test runs whole on
  Windows and macOS.
- Selection never drops a test from Linux unless it is marked for Windows or
  macOS only.
