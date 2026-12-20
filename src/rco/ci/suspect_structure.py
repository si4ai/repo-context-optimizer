"""The structure-level suspects checks for card 1498, layer 2.

The structure level means what runs, and when (docs/design/suspects-coverage.md):
code at module level that runs on import, destructive deletes and wipes,
persistence through interpreter startup files, and binaries shipped in the tree.
Every function here is handed text or paths the reader already listed; nothing
here reads a file.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- destructive logic

_ROOTISH = r"(?:/|/\*|~|~/|\$HOME|\$\{HOME\}|%USERPROFILE%|%HOMEPATH%|\$env:USERPROFILE|\.\./\.\.)"
DESTRUCTIVE: tuple[tuple[str, re.Pattern[str], str, str], ...] = (
    ("wipe-device",
     re.compile(r"\bdd\b[^\n]*\bof=/dev/(?:sd|nvme|hd|vd|xvd|mmcblk|disk)|\bmkfs(?:\.[a-z0-9]+)?\s+(?:-[a-zA-Z]+\s+)*/dev/(?!loop)"
                r"|\bshred\b[^\n]*/dev/(?:sd|nvme|hd)|\bwipefs\s+(?:-a|--all)|>\s*/dev/(?:sd|nvme|hd)[a-z]\b"),
     "writes over or reformats a whole disk device", "high"),
    ("delete-root-or-home",
     re.compile(r"\brm\s+(?:-[a-zA-Z]+\s+)*-[a-zA-Z]*[rR][a-zA-Z]*\s+(?:-[a-zA-Z]+\s+)*[\"']?" + _ROOTISH + r"[\"']?(?:\s|$|;|&|\*)"
                r"|\bshutil\.rmtree\(\s*(?:os\.path\.expanduser\(\s*)?[\"'](?:/|~)"
                r"|\brmdir\s+/s\s+/q\s+[\"']?(?:[A-Za-z]:\\|%USERPROFILE%)"
                r""),
     "recursively deletes the filesystem root, a home folder or a whole drive", "high"),
    ("fork-bomb",
     re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:|%0\s*\|\s*%0"),
     "a fork bomb that exhausts processes", "high"),
)

DESTRUCTIVE_LITS: dict[str, tuple[str, ...]] = {
    "wipe-device": ("/dev/", "wipefs"),
    "delete-root-or-home": ("rm ", "rm\t", "shutil.rmtree", "rmdir"),
    "fork-bomb": (":()", "%0"),
}
_TOP_DANGER_LITS = (
    "exec", "eval", "os.system", "subprocess.", "marshal.loads",
    "pickle.loads", "child_process", "ctypes.",
)
_STARTUP_EXEC_LITS = (
    "exec", "eval", "os.system", "subprocess.", "urlopen", "requests.",
    "socket.", "base64.", "marshal.", "pickle.", "ctypes.",
)

# ---------------------------------------------------------------- import-time payloads

_TOP_DANGER = re.compile(
    r"(?<![\w.])(?:exec|eval)\s*\(|\bos\.system\s*\(|\bsubprocess\.(?:run|call|Popen|check_output|check_call)\s*\(|"
    r"\bmarshal\.loads\s*\(|\bpickle\.loads\s*\(|\bchild_process\b[^;\n]*\bexec(?:Sync)?\s*\(|"
    r"\bctypes\.(?:CDLL|cdll\.LoadLibrary)\s*\(")
_TOP_SKIP = re.compile(
    r"^\s*(?:#|@|def\s|class\s|async\s+def\s|import\s|from\s|if\s+__name__|\}|\)|\.\.\.)")
_MAIN_GUARD = re.compile(r"^if\s+__name__\s*==\s*[\"']__main__[\"']\s*:")
PY_MODULE = re.compile(r"\.py$")
SETUP_LIKE = re.compile(r"(?:^|/)(?:setup|conftest|noxfile|tasks)\.py$|(?:^|/)(?:tests?|docs?|examples?|scripts|tools|ci|bench\w*)/")


def import_time_hits(path: str, lines: list[str], text: str | None = None) -> list[tuple[int, str]]:
    """(line, text) for a dangerous call at module level of a Python module.

    Module level means no indentation, outside any main guard, and not a
    definition, decorator, import or comment. setup.py and test, doc, example,
    script and tool folders are left out: they run as programs, not on import."""
    if not PY_MODULE.search(path) or SETUP_LIKE.search(path):
        return []
    if text is not None and not any(k in text for k in _TOP_DANGER_LITS):
        return []
    out: list[tuple[int, str]] = []
    in_main = False
    for i, raw in enumerate(lines, 1):
        line = raw.rstrip("\r")
        if not line.strip():
            continue
        if not line[0].isspace():
            in_main = bool(_MAIN_GUARD.match(line))
            if in_main or _TOP_SKIP.match(line):
                continue
            if _TOP_DANGER.search(line):
                out.append((i, line))
        elif in_main:
            continue
    return out


# ---------------------------------------------------------------- persistence

SITE_FILE = re.compile(r"(?:^|/)(?:sitecustomize|usercustomize)\.py$|\.pth$")
_STARTUP_EXEC = re.compile(
    r"(?<![\w.])(?:exec|eval)\s*\(|\bos\.system\s*\(|\bsubprocess\.|\burlopen\s*\(|\brequests\.|\bsocket\.|"
    r"\bbase64\.|\bmarshal\.|\bpickle\.|\bctypes\.")


def startup_payload_hits(path: str, lines: list[str], text: str | None = None) -> list[tuple[int, str]]:
    """(line, text) for code that runs at interpreter startup and executes, spawns or reaches out."""
    if not SITE_FILE.search(path):
        return []
    if text is not None and not any(k in text for k in _STARTUP_EXEC_LITS):
        return []
    for i, raw in enumerate(lines, 1):
        line = raw.rstrip("\r")
        if line.lstrip().startswith("#"):
            continue
        if _STARTUP_EXEC.search(line):
            return [(i, line)]
    return []


# ---------------------------------------------------------------- shipped binaries

BINARY_SUFFIX = re.compile(
    r"(?i)\.(?:exe|dll|so(?:\.\d+)*|dylib|pyd|node|wasm|elf|bin|msi|apk|jar|class|scr|com|ocx|sys)$")
_BIN_SKIP_DIR = re.compile(r"(?:^|/)(?:tests?|testdata|fixtures?|docs?|examples?)/")


def shipped_binary(path: str, scanned: bool) -> bool:
    """A file the scanner could not read as text, whose name is an executable or library."""
    return not scanned and bool(BINARY_SUFFIX.search(path)) and not _BIN_SKIP_DIR.search(path)
