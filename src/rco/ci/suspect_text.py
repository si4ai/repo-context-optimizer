"""Text-level rules for the suspects coverage matrix (card 1498, layer 1).

Text level means the bytes of a file, line by line (docs/design/suspects-coverage.md):
encoded blobs, high-entropy strings, strings rebuilt from pieces, a package name one or
two edits from a well-known name, and miner pool or command shapes. Each rule here gives
a candidate to review, never a verdict.

The regex rules join suspect_rules.RULES. The checks that need more than one regex on a
line (entropy, rebuilt pieces, rot13, the package's own name) are functions that return
plain tuples, and rco.ci.suspects turns them into hits. Nothing here reads a file: every
function is handed text the reader already read.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter

from rco.ci.suspect_rules import POPULAR

# ---------------------------------------------------------------- entropy

ENTROPY_MIN_LEN = 64
ENTROPY_MIN = 4.5  # bits per character; hex tops out at 4.0, so hashes and git shas stay under it
_TOKEN = re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/_-]{64,}={0,2}(?![A-Za-z0-9+/=_-])")
_DATA_URI = re.compile(r"(?:base64,|sha(?:256|384|512)-|integrity)")

# certificate and public-key material is high-entropy by design, so it is not read
CERT_PATH = re.compile(r"(?i)\.(?:pem|crt|cer|der|p7b|pub)$")
_PEM_BEGIN = re.compile(r"-----BEGIN ((?:TRUSTED |X509 )?(?:CERTIFICATE|PUBLIC KEY|X509 CRL|PKCS7))-----")
_PEM_END = "-----END {}-----"


def cert_file(path: str) -> bool:
    """A certificate, public key or trust bundle, by its file suffix."""
    return bool(CERT_PATH.search(path))


def pem_block_lines(lines: list[str]) -> set[int]:
    """1-based line numbers inside a certificate or public-key PEM block, its BEGIN and END
    lines included. A block left open runs to the end of the file. Private key blocks are
    not skipped here."""
    out: set[int] = set()
    label: str | None = None
    for i, raw in enumerate(lines, 1):
        if label is None:
            m = _PEM_BEGIN.search(raw)
            if m:
                label = m.group(1)
                out.add(i)
            continue
        out.add(i)
        if _PEM_END.format(label) in raw:
            label = None
    return out


def entropy(s: str) -> float:
    """The entropy of s, in bits per character."""
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values()) if n else 0.0


def _mixed(s: str) -> bool:
    return (any(c.islower() for c in s) and any(c.isupper() for c in s) and any(c.isdigit() for c in s))


def entropy_hits(line: str) -> list[tuple[str, float]]:
    """(token, entropy) for each high-entropy token on the line.

    A token counts when it is 64 or more characters of the base64 or base64url alphabet,
    mixes lower case, upper case and digits (so hex, hashes, git shas and CamelCase names
    do not count), has no path separator between words, and is at or above 4.5 bits."""
    out = []
    for m in _TOKEN.finditer(line):
        s = m.group(0).rstrip("=")
        if len(s) < ENTROPY_MIN_LEN or not _mixed(s):
            continue
        if _DATA_URI.search(line[max(0, m.start() - 12):m.start()]):
            continue
        h = entropy(s)
        if h >= ENTROPY_MIN:
            out.append((m.group(0), h))
    return out


# ---------------------------------------------------------------- rebuilt strings

_PIECE = r"(?:'(?:[^'\\\n]|\\.){1,16}'|\"(?:[^\"\\\n]|\\.){1,16}\")"
CONCAT = re.compile(rf"{_PIECE}(?:\s*\+\s*{_PIECE}){{3,}}")
JOINED = re.compile(rf"\.join\(\s*\[\s*{_PIECE}(?:\s*,\s*{_PIECE}){{3,}}")
_LIT = re.compile(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"")
_HIDDEN = re.compile(
    r"(?i)\beval\b|\bexec\b|https?://|\bimport\b|subprocess|os\.system|child_process|\bpopen\b|"
    r"/bin/(?:ba)?sh|\bcmd\.exe|powershell|base64|\bsocket\b|urlopen|requests\.|\bcurl\b|\bwget\b|"
    r"__import__|\bgetattr\b|\bcompile\b|stratum|\.onion\b")


def rebuilt_hits(line: str) -> list[str]:
    """The text a chain of four or more short string pieces rebuilds, when that text hides a
    call, a URL or a command. Pieces joined with + or passed to .join([...])."""
    out = []
    for rx in (CONCAT, JOINED):
        for m in rx.finditer(line):
            joined = "".join(a or b for a, b in _LIT.findall(m.group(0)))
            if _HIDDEN.search(joined):
                out.append(joined)
    return out


_ROT13 = str.maketrans(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
    "NOPQRSTUVWXYZABCDEFGHIJKLMnopqrstuvwxyzabcdefghijklm")
_ROT_SPAN = re.compile(r"[A-Za-z][A-Za-z0-9+/=:._-]{14,}[A-Za-z]")
_ROT_HIDDEN = re.compile(r"(?i)\b(?:eval|exec|import|subprocess|powershell|urlopen|socket)\b|https?://")
_ROT_LITS = ("riny", "rkrp", "vzcbeg", "fhocebprff", "cbjrefuryy", "heybcra", "fbpxrg", "uggc://", "uggcf://")


def rot13_hits(line: str) -> list[str]:
    """A run of letters (with URL punctuation) whose rot13 reads as a call, an import or a
    URL while the run itself does not."""
    out = []
    for m in _ROT_SPAN.finditer(line):
        s = m.group(0)
        turned = s.translate(_ROT13)
        if _ROT_HIDDEN.search(turned) and not _ROT_HIDDEN.search(s):
            out.append(turned)
    return out


# ---------------------------------------------------------------- the package's own name

_PYPROJECT = re.compile(r"(?:^|/)pyproject\.toml$")
_SETUP_CFG = re.compile(r"(?:^|/)setup\.cfg$")
_SETUP_PY = re.compile(r"(?:^|/)setup\.py$")
_PACKAGE_JSON = re.compile(r"(?:^|/)package\.json$")
_NAME_KV = re.compile(r"^\s*name\s*=\s*[\"']?([^\"'\s#]+)")
_SETUP_PY_NAME = re.compile(r"\bname\s*=\s*[\"']([^\"']+)[\"']")


def own_name(path: str, text: str) -> tuple[int, str] | None:
    """(line, name) of the package's own name in a manifest at any folder, or None.

    pyproject.toml: name in [project] or [tool.poetry]. setup.cfg: name in [metadata].
    setup.py: the first name= keyword. package.json: the top-level "name"."""
    base_ok = (_PYPROJECT.search(path), _SETUP_CFG.search(path), _SETUP_PY.search(path), _PACKAGE_JSON.search(path))
    if not any(base_ok):
        return None
    lines = text.split("\n")
    if base_ok[3]:
        try:
            obj = json.loads(text)
        except ValueError:
            return None
        name = obj.get("name") if isinstance(obj, dict) else None
        if not isinstance(name, str):
            return None
        for i, ln in enumerate(lines, 1):
            if re.match(r'^\s*"name"\s*:', ln):
                return i, name
        return 1, name
    if base_ok[2]:
        for i, ln in enumerate(lines, 1):
            m = _SETUP_PY_NAME.search(ln)
            if m and not ln.lstrip().startswith("#"):
                return i, m.group(1)
        return None
    want = ("project", "tool.poetry") if base_ok[0] else ("metadata",)
    section = ""
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if s.startswith("["):
            section = s.strip("[]").strip()
            continue
        m = _NAME_KV.match(ln)
        if m and section in want:
            return i, m.group(1)
    return None


def _dl(a: str, b: str, limit: int) -> int:
    """Edit distance counting a swap of neighbours (optimal string alignment), capped at limit + 1."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return min(prev[-1], limit + 1)


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def near_popular(name: str) -> tuple[str, int] | None:
    """(well-known name, distance) when the package name is a near miss of one, else None.

    One edit for names under 8 characters, two for longer ones. An exact match, a scoped
    npm name (@scope/name), and a name under 5 characters are never near misses."""
    if name.startswith("@") or "/" in name:
        return None
    n = normalize(name)
    if len(n) < 5 or n in POPULAR:
        return None
    limit = 2 if len(n) >= 8 else 1
    best: tuple[str, int] | None = None
    for p in sorted(POPULAR):
        d = _dl(n, p, limit)
        if d <= limit and d > 0 and (best is None or d < best[1]):
            best = (p, d)
    return best
