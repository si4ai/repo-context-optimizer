"""Read a Dockerfile into instructions and a Compose file into plain data (no dependencies).

Dockerfile: parser directives (`# escape=`), comment lines, line
continuations and heredocs (`RUN <<EOF`) as Docker reads them. Compose: a
small block YAML reader for mappings, block and flow sequences and scalars,
with anchors (`&name`), aliases (`*name`) and merge keys (`<<: *name`,
`<<: [*a, *b]`), which Compose files use to share `x-` blocks between
services (card 1430); tags and block scalar text are skipped. Both are best
effort: what they cannot follow is left out, never guessed.
"""
from __future__ import annotations

import fnmatch
import re
import shlex
from dataclasses import dataclass

DOCKERFILE_NAMES = ("Dockerfile", "Dockerfile.*", "Dockerfile-*", "*.Dockerfile", "*.dockerfile",
                    "dockerfile", "Containerfile", "Containerfile.*")
COMPOSE_NAMES = ("compose.yaml", "compose.yml", "compose.*.yaml", "compose.*.yml",
                 "docker-compose*.yml", "docker-compose*.yaml")
NAMES = DOCKERFILE_NAMES + COMPOSE_NAMES
_COMPOSE = re.compile("|".join(fnmatch.translate(n) for n in COMPOSE_NAMES))
_DOCKERFILE = re.compile("|".join(fnmatch.translate(n) for n in DOCKERFILE_NAMES))
_DIRECTIVE = re.compile(r"^#\s*([a-zA-Z]+)\s*=\s*(\S+)\s*$")
_HEREDOC = re.compile(r"<<(-?)([\"']?)([A-Za-z_][\w]*)\2")
_VAR = re.compile(r"\$(?:\{([A-Za-z_]\w*)(?:(:?[-+])([^}]*))?\}|([A-Za-z_]\w*))")


def base(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def is_compose(path: str) -> bool:
    return bool(_COMPOSE.match(base(path)))


def is_dockerfile(path: str) -> bool:
    return bool(_DOCKERFILE.match(base(path))) and not is_compose(path)


def is_docker(path: str) -> bool:
    return is_dockerfile(path) or is_compose(path)


@dataclass(frozen=True, slots=True)
class Instr:
    word: str  # upper case: FROM, COPY, RUN, ...
    args: str  # the rest, continuations joined with a space
    line: int  # 1-based line of the instruction word


def instructions(text: str) -> list[Instr]:
    """The instructions of a Dockerfile, in order."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    escape = "\\"
    i = 0
    while i < len(lines):  # parser directives: only before any other line
        m = _DIRECTIVE.match(lines[i].strip())
        if not m:
            break
        if m.group(1).lower() == "escape" and m.group(2) in ("\\", "`"):
            escape = m.group(2)
        i += 1
    out: list[Instr] = []
    while i < len(lines):
        raw = lines[i].strip()
        i += 1
        if not raw or raw.startswith("#"):
            continue
        start = i
        parts = []
        cur = raw
        while cur.endswith(escape):
            parts.append(cur[:-1].strip())
            cur = ""
            while i < len(lines):
                nxt = lines[i].strip()
                i += 1
                if not nxt or nxt.startswith("#"):
                    continue  # a blank or comment line inside a continuation is dropped
                cur = nxt
                break
            if not cur:
                break
        parts.append(cur)
        joined = " ".join(p for p in parts if p)
        word, _, args = joined.partition(" ")
        if not word.isalpha():
            continue
        for m in _HEREDOC.finditer(args):  # skip each heredoc body to its terminator
            tag = m.group(3)
            while i < len(lines):
                body = lines[i]
                i += 1
                if (body.lstrip("\t") if m.group(1) else body) == tag:
                    break
        out.append(Instr(word.upper(), args.strip(), start))
    return out


def flags(args: str) -> tuple[dict[str, str], list[str]]:
    """`--name=value` flags at the front, and the remaining words (JSON array form too)."""
    words = _words(args)
    opts: dict[str, str] = {}
    while words and words[0].startswith("--"):
        k, _, v = words.pop(0)[2:].partition("=")
        opts[k] = v
    if len(words) == 1 and words[0].startswith("["):
        words = _json_words(words[0])
    return opts, words


def _words(args: str) -> list[str]:
    s = args.strip()
    lead: list[str] = []
    while s.startswith("--"):  # flags first, then a JSON array keeps its spaces
        w, _, s = s.partition(" ")
        lead.append(w)
        s = s.strip()
    if s.startswith("["):
        return lead + [s]
    try:
        return lead + shlex.split(s, posix=True)
    except ValueError:
        return lead + s.split()


def _json_words(s: str) -> list[str]:
    import json
    try:
        v = json.loads(s)
    except ValueError:
        return s.strip("[]").replace('"', "").split(",")
    return [str(x) for x in v] if isinstance(v, list) else [s]


def pairs(args: str) -> list[tuple[str, str]]:
    """ARG / ENV / LABEL operands: `A=1 B="two"`, or the legacy `ENV A one two`."""
    words = _words(args)
    if words and "=" not in words[0]:
        return [(words[0], " ".join(words[1:]))]
    out = []
    for w in words:
        k, eq, v = w.partition("=")
        out.append((k, v) if eq else (k, ""))
    return out


def substitute(text: str, values: dict[str, str]) -> str:
    """`$X`, `${X}`, `${X:-d}` and `${X:+v}` from values; an unknown name stays as written."""
    def one(m: re.Match) -> str:
        name = m.group(1) or m.group(4)
        op, word = m.group(2), m.group(3)
        val = values.get(name)
        if op in ("-", ":-"):
            return val if val else (word or "")
        if op in ("+", ":+"):
            return (word or "") if val else ""
        return val if val is not None else m.group(0)
    return _VAR.sub(one, text)


# Compose: block YAML ----------------------------------------------------------

def _strip_comment(s: str) -> str:
    q = ""
    for j, ch in enumerate(s):
        if q:
            if ch == q:
                q = ""
        elif ch in "\"'" and (j == 0 or s[j - 1] in " \t:-[{,"):
            q = ch
        elif ch == "#" and (j == 0 or s[j - 1] in " \t"):
            return s[:j].rstrip()
    return s.rstrip()


def _lines(text: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    skip_above: int | None = None
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        body = raw.rstrip()
        stripped = body.lstrip(" ")
        indent = len(body) - len(stripped)
        if skip_above is not None:
            if not stripped or indent > skip_above:
                continue
            skip_above = None
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        stripped = _strip_comment(stripped)
        if not stripped:
            continue
        out.append((indent, stripped))
        if re.search(r"(?:^|:|-)\s*[|>][-+0-9]*$", stripped):
            skip_above = indent
    return out


def scalar(v: str) -> object:
    v = v.strip()
    if v.startswith(("&", "!")):  # an anchor or a tag before the value
        v = v.partition(" ")[2].strip()
    if v.startswith("[") and v.endswith("]"):
        return [scalar(x) for x in _flow_items(v[1:-1])]
    if v.startswith("{") and v.endswith("}"):
        out = {}
        for item in _flow_items(v[1:-1]):
            k, _, val = item.partition(":")
            out[str(scalar(k))] = scalar(val)
        return out
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def _flow_items(s: str) -> list[str]:
    out, depth, q, cur = [], 0, "", []
    for ch in s:
        if q:
            q = "" if ch == q else q
        elif ch in "\"'":
            q = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            out.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    if "".join(cur).strip():
        out.append("".join(cur).strip())
    return out


_KEY = re.compile(r"^(\"[^\"]*\"|'[^']*'|[^\s\"'#][^:]*?)\s*:(?:\s+(.*))?$")


def yaml_load(text: str) -> object:
    """A block YAML document as dicts, lists and strings (best effort)."""
    lines = _lines(text)
    if not lines:
        return None
    val, _ = _node(lines, 0, lines[0][0], {})
    return val


_ANCHOR = re.compile(r"^&([^\s\[\]{},]+)(?:\s+(.*))?$")
_ALIAS = re.compile(r"^\*([^\s\[\]{},]+)$")


def _is_item(s: str) -> bool:
    return s == "-" or s.startswith("- ")


def _value(rest: str, anchors: dict) -> object:
    """A scalar or flow value; `*name` is the anchored value, `[*a, *b]` a list of them."""
    m = _ALIAS.match(rest)
    if m:
        return anchors.get(m.group(1))
    if rest.startswith("[") and rest.endswith("]") and "*" in rest:
        return [_value(x, anchors) for x in _flow_items(rest[1:-1])]
    return scalar(rest)


def _node(lines: list[tuple[int, str]], i: int, ind: int, anchors: dict) -> tuple[object, int]:
    if _is_item(lines[i][1]):
        return _seq(lines, i, ind, anchors)
    return _map(lines, i, ind, anchors)


def _below(lines: list[tuple[int, str]], i: int, ind: int) -> bool:
    """A nested node starts at line i under a key or item at indent ind."""
    return i < len(lines) and (lines[i][0] > ind or (lines[i][0] == ind and _is_item(lines[i][1])))


def _seq(lines: list[tuple[int, str]], i: int, ind: int, anchors: dict) -> tuple[list, int]:
    out: list = []
    while i < len(lines) and lines[i][0] == ind and _is_item(lines[i][1]):
        item = lines[i][1][1:].strip()
        name = ""
        if (am := _ANCHOR.match(item)) and not _KEY.match(item):
            name, item = am.group(1), (am.group(2) or "").strip()
        if not item:
            if i + 1 < len(lines) and lines[i + 1][0] > ind:
                v, i = _node(lines, i + 1, lines[i + 1][0], anchors)
            else:
                v, i = None, i + 1
        elif _KEY.match(item) and not item.startswith(("[", "{", "\"", "'", "*")):
            lines[i] = (ind + len(lines[i][1]) - len(item), item)  # a mapping inside the item
            v, i = _map(lines, i, lines[i][0], anchors)
        else:
            v, i = _value(item, anchors), i + 1
        if name:
            anchors[name] = v
        out.append(v)
    return out, i


def _map(lines: list[tuple[int, str]], i: int, ind: int, anchors: dict) -> tuple[dict, int]:
    out: dict = {}
    merged: dict = {}  # `<<:` keys; a key the mapping sets itself wins
    while i < len(lines):
        li, s = lines[i]
        if li < ind or (li == ind and _is_item(s)):
            break
        if li > ind:  # nothing at this depth claims it
            i += 1
            continue
        m = _KEY.match(s)
        if not m:
            i += 1
            continue
        key, rest = str(scalar(m.group(1))), (m.group(2) or "").strip()
        i += 1
        name = ""
        if am := _ANCHOR.match(rest):
            name, rest = am.group(1), (am.group(2) or "").strip()
        elif rest.startswith("!") and " " not in rest:
            rest = ""  # `key: !tag` with the value below
        if not rest and not name and i < len(lines) and lines[i][0] > ind \
                and (am := _ANCHOR.match(lines[i][1])) and not am.group(2):
            name, i = am.group(1), i + 1  # the anchor alone on the line below the key
        if rest:
            v = _value(rest, anchors)
        elif _below(lines, i, ind):
            v, i = _node(lines, i, lines[i][0], anchors)
        else:
            v = None
        if name:
            anchors[name] = v
        if key == "<<":
            for part in (v if isinstance(v, list) else [v]):
                if isinstance(part, dict):
                    for k, x in part.items():
                        merged.setdefault(k, x)
            continue
        out[key] = v
    for k, x in merged.items():
        out.setdefault(k, x)
    return out, i
