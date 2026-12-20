"""The behavior-level suspects checks for card 1498, layer 3.

The behavior level reads capabilities and flows on rco's import graph
(docs/design/suspects-coverage.md): a source reaching a sink, a file or
import chain that pairs capture, secrets, downloads, compute or persistence
with network or execution, and an entry module that imports import-time code.
Nothing here reads a file: every function is handed text, hits or edges the
reader already built.
"""
from __future__ import annotations

import re
from bisect import bisect_right
from collections import deque
from typing import Mapping, Sequence

# ---------------------------------------------------------------- capability patterns

_SPY_CAPTURE = re.compile(
    r"\bImageGrab\.grab\b|\bmss\.mss\s*\(|\bpyautogui\.screenshot\b|\bdesktopCapturer\b|"
    r"\bCGWindowListCreateImage\b|\bpynput\.keyboard\b|\bkeyboard\.(?:on_press|hook|record)\s*\(|"
    r"\bSetWindowsHookEx\w*\b|\bGetAsyncKeyState\b|\bCGEventTapCreate\b|\biohook\b|"
    r"\bpyperclip\.paste\s*\(|\bclipboard\.readText\s*\(|\bGetClipboardData\b|"
    r"\bpbpaste\b|\bxclip\b[^\n]*-o\b|\bxsel\b[^\n]*-o\b|\.clipboard_get\s*\(|"
    r"\bbrowser_cookie3\b|\brookiepy\b")

_COMPUTE_LOOP = re.compile(
    r"\bwhile\s+(?:True|true|1)\s*[:(]|\bfor\s*\(\s*;\s*;\s*\)")
_COMPUTE_WORK = re.compile(
    r"\bhashlib\.(?:sha256|sha512|blake2[bs]|scrypt|pbkdf2_hmac)\b|"
    r"\bcrypto\.createHash\b|\bWebAssembly\.instantiate\b|\bnew\s+Worker\s*\(|"
    r"\bnonce\b")

_FS_WALK = re.compile(
    r"\bos\.walk\s*\(|\.rglob\s*\(|\bfs\.readdirSync\s*\(|\bfilepath\.Walk\s*\(")
_FS_DELETE = re.compile(
    r"\bos\.(?:remove|unlink)\s*\(|\bshutil\.rmtree\s*\(|\bfs\.(?:unlinkSync|rmSync)\s*\(|\bos\.RemoveAll\s*\(")
_FS_OUTSIDE = re.compile(
    r"\bexpanduser\s*\(|\bPath\.home\s*\(|\bos\.homedir\s*\(|\$HOME\b|%USERPROFILE%|"
    r"[\"']/(?:etc|var|usr|home|root|Users)(?:/|[\"'])")

NEAR_LINES = 10
_ENTRY_FILE = re.compile(r"(?:^|/)(?:__init__\.py|index\.(?:js|ts|mjs|cjs))$")
_COMMENT = re.compile(r"^\s*(?:#|//|/\*|\*(?:\s|/|$)|--\s|;|REM\s|<!--)")
_IMPORT_ONLY = re.compile(r"^\s*(?:import|from)\s")
_DEF_FETCH = re.compile(r"^\s*(?:async\s+)?def\s+fetch\s*\(")
_METHOD_FETCH = re.compile(r"\.fetch\s*\(")
_PROSE_AIOHTTP = re.compile(r"\(aiohttp\)")
_REAL_SEND = re.compile(
    r"requests\.(?:post|put|get)\(|urlopen\(|http\.client|\bhttpx\.|aiohttp\.|(?<![.\w])fetch\(|"
    r"\baxios\b|XMLHttpRequest|sendBeacon|https?\.request|http\.(?:Post|NewRequest)\(|"
    r"socket\.(?:send|sendall|sendto)\(|\.sendall\(|smtplib|\bcurl\b|\bwget\b")


_SPY_LITS = (
    "ImageGrab.grab", "mss.mss", "pyautogui.screenshot", "desktopCapturer",
    "CGWindowListCreateImage", "pynput.keyboard", "keyboard.",
    "SetWindowsHookEx", "GetAsyncKeyState", "CGEventTapCreate", "iohook",
    "pyperclip.paste", "clipboard.readText", "GetClipboardData",
    "pbpaste", "xclip", "xsel", ".clipboard_get",
    "browser_cookie3", "rookiepy",
)
_COMPUTE_LOOP_LITS = ("while", "for")
_COMPUTE_WORK_LITS = ("hashlib.", "crypto.createHash", "WebAssembly.instantiate", "Worker", "nonce")
_FS_WALK_LITS = ("os.walk", ".rglob", "fs.readdirSync", "filepath.Walk")
_FS_DELETE_LITS = ("os.remove", "os.unlink", "shutil.rmtree", "fs.unlinkSync", "fs.rmSync", "os.RemoveAll")
_FS_OUTSIDE_LITS = (
    "expanduser", "Path.home", "os.homedir", "$HOME", "%USERPROFILE%",
    "/etc", "/var", "/usr", "/home", "/root", "/Users",
)


def _lit_indices(lits: Sequence[str], text: str, starts: Sequence[int]) -> list[int]:
    found: set[int] = set()
    for lit in lits:
        pos = text.find(lit)
        while pos != -1:
            idx = bisect_right(starts, pos) - 1
            found.add(idx)
            pos = text.find(lit, starts[idx + 1])
    return sorted(found)


def _match_lines(lines: Sequence[str], rx: re.Pattern[str],
                 text: str | None = None, starts: Sequence[int] | None = None,
                 lits: Sequence[str] = ()) -> list[int]:
    out: list[int] = []
    if text is not None and starts is not None and lits:
        for idx in _lit_indices(lits, text, starts):
            line = lines[idx].rstrip("\r")
            if _COMMENT.match(line):
                continue
            if rx.search(line[:4000]):
                out.append(idx + 1)
        return out
    for i, raw in enumerate(lines, 1):
        line = raw.rstrip("\r")
        if _COMMENT.match(line):
            continue
        if rx.search(line[:4000]):
            out.append(i)
    return out


def _first_match(lines: Sequence[str], rx: re.Pattern[str],
                 text: str | None = None, starts: Sequence[int] | None = None,
                 lits: Sequence[str] = ()) -> int:
    if text is not None and starts is not None and lits:
        for idx in _lit_indices(lits, text, starts):
            line = lines[idx].rstrip("\r")
            if _COMMENT.match(line):
                continue
            if rx.search(line[:4000]):
                return idx + 1
        return 0
    for i, raw in enumerate(lines, 1):
        line = raw.rstrip("\r")
        if _COMMENT.match(line):
            continue
        if rx.search(line[:4000]):
            return i
    return 0


def spy_line(lines: Sequence[str], text: str | None = None,
             starts: Sequence[int] | None = None) -> int:
    """First non-comment line with a screen, key, clipboard or browser-store capture, or 0."""
    return _first_match(lines, _SPY_CAPTURE, text, starts, _SPY_LITS)


def compute_line(lines: Sequence[str], text: str | None = None,
                 starts: Sequence[int] | None = None) -> int:
    """First line of a sustained compute loop with hashing or worker calls within 15 lines, or 0."""
    if text is not None and not any(k in text for k in _COMPUTE_WORK_LITS):
        return 0
    loops = _match_lines(lines, _COMPUTE_LOOP, text, starts, _COMPUTE_LOOP_LITS)
    if not loops:
        return 0
    works = _match_lines(lines, _COMPUTE_WORK, text, starts, _COMPUTE_WORK_LITS)
    if not works:
        return 0
    for lp in loops:
        if any(0 <= wk - lp <= 15 for wk in works):
            return lp
    return 0


def walk_delete_line(lines: Sequence[str], text: str | None = None,
                     starts: Sequence[int] | None = None) -> int:
    """First delete line when a file walks directories and deletes outside the package, or 0."""
    walk = _first_match(lines, _FS_WALK, text, starts, _FS_WALK_LITS)
    if not walk:
        return 0
    dele = _first_match(lines, _FS_DELETE, text, starts, _FS_DELETE_LITS)
    if not dele:
        return 0
    # The home or system path must sit next to the walk or the delete; a Path.home()
    # elsewhere in the file (a config lookup) does not make a local cache cleanup a wipe.
    near = [n for n in _match_lines(lines, _FS_OUTSIDE, text, starts, _FS_OUTSIDE_LITS)
            if abs(n - walk) <= NEAR_LINES or abs(n - dele) <= NEAR_LINES]
    return dele if near else 0


def _is_net_call(line: str) -> bool:
    if _IMPORT_ONLY.match(line) or _DEF_FETCH.match(line) or _PROSE_AIOHTTP.search(line):
        return False
    if _METHOD_FETCH.search(line) and not _REAL_SEND.search(line):
        return False
    return True


# ---------------------------------------------------------------- per-file capability summary

GRAPH_CAPS = frozenset({"spy", "secret", "download", "import_time", "compute", "persist", "destruct"})


def file_caps(lines: Sequence[str], hits: Sequence[object],
              full_text: str | None = None, starts: Sequence[int] | None = None) -> dict[str, int]:
    """Capability -> first line in one file, for graph-level checks and diff power checks."""
    caps: dict[str, int] = {}

    def put(name: str, line: int) -> None:
        if line and (name not in caps or line < caps[name]):
            caps[name] = line

    for h in hits:
        cap = getattr(h, "cap", "")
        line = getattr(h, "line", 0)
        rule = getattr(h, "rule", "")
        conf = getattr(h, "conf", "")
        tags = getattr(h, "tags", ())
        text = lines[line - 1] if 1 <= line <= len(lines) else ""
        if cap == "net" and not _is_net_call(text):
            continue
        if cap == "exec" and rule == "dyn-import" and conf == "low":
            continue
        if cap:
            put(cap, line)
        for tag in ("send", "download", "run", "gate"):
            if tag in tags:
                if tag in ("send", "download") and not _is_net_call(text):
                    continue
                put(tag, line)
        if rule == "import-time-call":
            put("import_time", line)
        if rule in ("wipe-device", "delete-root-or-home", "fork-bomb"):
            put("destruct", line)
        if rule == "startup-payload":
            put("persist", line)
    put("spy", spy_line(lines, full_text, starts))
    put("compute", compute_line(lines, full_text, starts))
    put("destruct", walk_delete_line(lines, full_text, starts))
    return caps


# ---------------------------------------------------------------- intra-file behavior checks

def intra_file_hits(lines: Sequence[str], hits: Sequence[object],
                    caps: Mapping[str, int], text: str | None = None,
                    starts: Sequence[int] | None = None) -> list[tuple[int, str, int, str, str]]:
    """(line, rule, sign, conf, why) for behavior pairs inside one file."""
    out: list[tuple[int, str, int, str, str]] = []
    if "spy" in caps and ("send" in caps or "net" in caps):
        out.append((caps["spy"], "spyware-exfil", 7, "high",
                    "captures screen, keys, clipboard or browser data and reaches the network"))
    if "compute" in caps and ("send" in caps or "net" in caps):
        out.append((caps["compute"], "miner-compute-net", 6, "medium",
                    "sustained hashing or worker loop in a file that also reaches the network"))
    walk_del = walk_delete_line(lines, text, starts) if "destruct" in caps else 0
    if walk_del:
        out.append((walk_del, "home-walk-delete", 8, "high",
                    "walks directories and deletes files under a home or system path"))
    if "persist" in caps and ("send" in caps or "download" in caps):
        out.append((caps["persist"], "persist-with-net", 8, "medium",
                    "writes a startup or persistence location in a file that also reaches the network"))
    if "download" in caps and ("run" in caps or "exec" in caps):
        dl_lines = [getattr(h, "line", 0) for h in hits
                    if "download" in getattr(h, "tags", ())
                    and _is_net_call(lines[getattr(h, "line", 0) - 1] if 1 <= getattr(h, "line", 0) <= len(lines) else "")]
        run_lines = [getattr(h, "line", 0) for h in hits
                     if ("run" in getattr(h, "tags", ()) or getattr(h, "cap", "") == "exec")
                     and not (getattr(h, "rule", "") == "dyn-import" and getattr(h, "conf", "") == "low")]
        same = {getattr(h, "line", 0) for h in hits if getattr(h, "rule", "") in ("fetch-pipe-shell", "decode-run-line")}
        for dl in dl_lines:
            if dl in same:
                continue
            if any(0 < rn - dl <= 20 for rn in run_lines):
                out.append((dl, "download-and-run", 8, "medium",
                            "downloads data and runs or evaluates code within a few lines"))
                break
    return out


# ---------------------------------------------------------------- graph-level behavior checks

MAX_HOPS = 3


def _reachable(start: str, edges: Mapping[str, Sequence[str]]) -> list[str]:
    """In-repo files reachable from start within MAX_HOPS import edges (start excluded)."""
    seen: set[str] = {start}
    q: deque[tuple[str, int]] = deque([(start, 0)])
    out: list[str] = []
    while q:
        cur, depth = q.popleft()
        if depth >= MAX_HOPS:
            continue
        for nxt in edges.get(cur, ()):
            if nxt not in seen:
                seen.add(nxt)
                out.append(nxt)
                q.append((nxt, depth + 1))
    return out


def graph_can_fire(caps_by_path: Mapping[str, Mapping[str, int]],
                   skip_path: object,
                   path_has_edges: object) -> bool:
    """True only when at least one cross-file rule in graph_findings can possibly fire."""
    eligible: list[tuple[str, Mapping[str, int]]] = [
        (p, c) for p, c in caps_by_path.items() if not skip_path(p) and path_has_edges(p)
    ]
    if len(eligible) < 2:
        return False
    all_caps: set[str] = set()
    has_entry = False
    for p, c in eligible:
        all_caps.update(c)
        if not has_entry and _ENTRY_FILE.search(p):
            has_entry = True
    if has_entry and "import_time" in all_caps:
        if any(not _ENTRY_FILE.search(p) and "import_time" in c for p, c in eligible):
            return True
        if sum(1 for p, c in eligible if _ENTRY_FILE.search(p)) >= 2:
            return True
    def has_pair(a: str, bs: tuple[str, ...]) -> bool:
        if a not in all_caps or not any(b in all_caps for b in bs):
            return False
        a_only = any(a in c and not any(b in c for b in bs) for _, c in eligible)
        b_only = any(any(b in c for b in bs) and a not in c for _, c in eligible)
        return a_only or b_only
    return (
        has_pair("spy", ("send", "net"))
        or has_pair("secret", ("send",))
        or has_pair("download", ("exec",))
        or has_pair("compute", ("send", "net"))
        or (
            "persist" in all_caps
            and ("send" in all_caps or "download" in all_caps)
            and any("persist" in c and "send" not in c and "download" not in c for _, c in eligible)
        )
    )


def graph_findings(edges: Mapping[str, Sequence[str]],
                   caps_by_path: Mapping[str, Mapping[str, int]],
                   skip_path: object) -> list[tuple[str, int, int, str, str, str, str]]:
    """(path, line, sign, rule, conf, why, text) from cross-file import flows on rco's graph.

    Each rule fires only when the two halves sit in different files linked by imports, so it
    adds what a per-file scan cannot see without repeating intra-file hits."""
    out: list[tuple[str, int, int, str, str, str, str]] = []
    seen: set[tuple[str, str]] = set()

    def emit(path: str, line: int, sign: int, rule: str, conf: str, why: str, peer: str) -> None:
        if (path, rule) in seen:
            return
        seen.add((path, rule))
        out.append((path, line, sign, rule, conf, why, f"{path} -> {peer}"))

    for src in sorted(edges):
        if skip_path(src):
            continue
        sc = caps_by_path.get(src, {})
        reach = [d for d in _reachable(src, edges) if not skip_path(d)]
        if not reach:
            continue
        if _ENTRY_FILE.search(src):
            for dst in reach:
                dc = caps_by_path.get(dst, {})
                if "import_time" in dc:
                    emit(src, 1, 1, "graph-import-payload", "medium",
                         f"entry module imports {dst}, which runs code at import time", dst)
                    break
        for dst in reach:
            dc = caps_by_path.get(dst, {})
            if "spy" in sc and "send" not in sc and "net" not in sc and ("send" in dc or "net" in dc):
                emit(src, sc["spy"], 7, "graph-spyware-exfil", "high",
                     f"captures screen, keys, clipboard or browser data and imports network module {dst}", dst)
            elif ("send" in sc or "net" in sc) and "spy" not in sc and "spy" in dc:
                emit(src, sc.get("send") or sc["net"], 7, "graph-spyware-exfil", "high",
                     f"reaches the network and imports capture module {dst}", dst)
            if "secret" in sc and "send" not in sc and "send" in dc:
                emit(src, sc["secret"], 7, "graph-secret-exfil", "medium",
                     f"reads secrets or the environment and imports network-sending module {dst}", dst)
            elif "send" in sc and "secret" not in sc and "secret" in dc:
                emit(src, sc["send"], 7, "graph-secret-exfil", "medium",
                     f"sends data out and imports secret-reading module {dst}", dst)
            if "download" in sc and "exec" not in sc and "exec" in dc:
                emit(src, sc["download"], 8, "graph-download-exec", "medium",
                     f"downloads data and imports dynamic-execution module {dst}", dst)
            elif "exec" in sc and "download" not in sc and "download" in dc:
                emit(src, sc["exec"], 8, "graph-download-exec", "medium",
                     f"runs dynamic code and imports downloading module {dst}", dst)
            if "compute" in sc and "send" not in sc and "net" not in sc and ("send" in dc or "net" in dc):
                emit(src, sc["compute"], 6, "graph-miner-net", "medium",
                     f"sustained compute loop imports network module {dst}", dst)
            elif ("send" in sc or "net" in sc) and "compute" not in sc and "compute" in dc:
                emit(src, sc.get("send") or sc["net"], 6, "graph-miner-net", "medium",
                     f"reaches the network and imports compute-loop module {dst}", dst)
            if "persist" in sc and "send" not in sc and "download" not in sc and ("send" in dc or "download" in dc):
                emit(src, sc["persist"], 8, "graph-persist-net", "medium",
                     f"writes a persistence location and imports network module {dst}", dst)
    return out
