"""CLI commands and flags for Thor classes (tree-contract section 6).

Read from one file, nothing compiled or run. A class `< Thor` is a COMMAND named by its class
name in kebab case; each `desc "serve SRC", "text"` followed by a `def` is a subcommand
`shop serve` (the first word of the usage; the other words are FLAG children named by the
argument), and `subcommand "db", Db` mounts the commands of class Db under `shop db`. The
`option` and `method_option` calls before the def, and the class's `class_option` calls, are FLAG
children: `option :dry_run, aliases: "-d"` is `--dry-run` with short `-d`. A file that has no
Thor class gives no nodes.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile
from rco.lang.cmdtext import kebab, split_commas, strings, unique
from rco.lang.engine import scan
from rco.lang.ruby.lex import ruby_blocks

_CLASS = re.compile(r"[ \t]+([A-Z]\w*(?:::\w+)*)\s*<\s*Thor\b")
_LINE = re.compile(r"^[ \t]*(desc|method_option|option|class_option|subcommand|def)\b[ \t(]*(.*)$", re.M)
_ALIASES = re.compile(r"\baliases\s*(?::|=>)\s*(\[[^\]]*\]|%w\[[^\]]*\]|['\"][^'\"]*['\"])")
_DESC = re.compile(r"\b(?:desc|description)\s*(?::|=>)\s*['\"]((?:\\.|[^'\"\\])*)['\"]")


def _flag(args: str) -> Node | None:
    nm = re.match(r"\s*:?['\"]?(\w+)", args)
    if not nm:
        return None
    am = _ALIASES.search(args)
    short = ""
    if am:
        got = re.findall(r"-\w\b", am.group(1))
        short = got[0] if got else ""
    dm = _DESC.search(args)
    attrs = (("short", short),) if short else ()
    return Node(Kind.FLAG, "--" + nm.group(1).replace("_", "-"), doc=dm.group(1) if dm else "", attrs=attrs)


def _thor_classes(s) -> list[dict]:
    out: list[dict] = []
    code = s.code
    for kw, a, after, b, _after_end in ruby_blocks(code):
        if kw != "class":
            continue
        hm = _CLASS.match(code, after)
        if not hm:
            continue
        body_lo = code.find("\n", after) + 1
        cmds: list[tuple[str, str, list[Node]]] = []
        class_opts: list[Node] = []
        subs: list[tuple[str, str]] = []
        desc: tuple[str, str] | None = None
        opts: list[Node] = []
        for m in _LINE.finditer(s.nc, body_lo, b):
            what, rest = m.group(1), m.group(2)
            if what == "desc":
                got = split_commas(rest)
                usage = (strings(got[0]) or [""])[0] if got else ""
                text = (strings(got[1]) or [""])[0] if len(got) > 1 else ""
                desc = (usage, text)
                opts = []
            elif what in ("option", "method_option"):
                f = _flag(rest)
                if f:
                    opts.append(f)
            elif what == "class_option":
                f = _flag(rest)
                if f:
                    class_opts.append(f)
            elif what == "subcommand":
                got = split_commas(rest)
                if len(got) > 1:
                    subs.append(((strings(got[0]) or [re.sub(r"\W", "", got[0])])[0], got[1].split("::")[-1].strip("() ")))
            elif what == "def" and desc and desc[0]:
                words = desc[0].split()
                args = [Node(Kind.FLAG, kebab(w.strip("[]<>.").lower()), doc="") for w in words[1:] if w.strip("[]<>.")]
                cmds.append((words[0], desc[1], opts + args))
                desc, opts = None, []
        out.append({"name": hm.group(1).split("::")[-1], "cmds": cmds, "class_opts": class_opts, "subs": subs})
    return out


def _commands(s) -> list[Node]:
    classes = _thor_classes(s)
    by_name = {c["name"]: c for c in classes}
    children = {cn for c in classes for _, cn in c["subs"] if cn in by_name}
    out: list[Node] = []

    def walk(c: dict, prefix: str, seen: frozenset[str]) -> None:
        flags = tuple(unique(list(c["class_opts"])))
        if prefix and not any(n.name == prefix for n in out) and (flags or c["cmds"]):
            out.append(Node(Kind.COMMAND, prefix, children=flags))
        for name, text, fl in c["cmds"]:
            out.append(Node(Kind.COMMAND, f"{prefix} {name}".strip(), doc=text,
                            children=tuple(unique(fl + list(c["class_opts"])))))
        for sub, cn in c["subs"]:
            if cn in by_name and cn not in seen:
                walk(by_name[cn], f"{prefix} {sub}".strip(), seen | {cn})

    for c in classes:
        if c["name"] not in children:
            walk(c, kebab(c["name"]), frozenset({c["name"]}))
    return unique(out)


_OPTPARSE_ON = re.compile(r"\.on\s*\(([^\n)]+)\)")
_RAKE_DESC = re.compile(r"""^[ \t]*desc\s+(?:"((?:\\.|[^"\\\n])*)"|'((?:\\.|[^'\\\n])*)')""", re.M)
_RAKE_TASK = re.compile(r"""^[ \t]*task\s+(?::([\w-]+)|(["'])([\w:-]+)\2)""", re.M)
_RAKE_NS = re.compile(r"""^[ \t]*namespace\s+(?::([\w-]+)|(["'])([\w:-]+)\2)\s+do\b""", re.M)


def _optparser_commands(s, path: str) -> list[Node]:
    if "OptionParser" not in s.text:
        return []
    flags: list[Node] = []
    for m in _OPTPARSE_ON.finditer(s.nc):
        if s.code[m.start()] == " ":
            continue
        strs = strings(m.group(1))
        long_f, short_f, doc = "", "", ""
        for st in strs:
            head = st.strip().split()[0] if st.strip() else ""
            if head.startswith("--"):
                long_f = head.split("=")[0].split("[")[0]
            elif head.startswith("-") and len(head) == 2:
                short_f = head
            elif st.strip() and not doc:
                doc = st.strip()
        if long_f or short_f:
            attrs = (("short", short_f),) if short_f and long_f else ()
            flags.append(Node(Kind.FLAG, long_f or short_f, doc=doc, attrs=attrs))
    if not flags:
        return []
    stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return [Node(Kind.COMMAND, kebab(stem), children=tuple(unique(flags)))]


def _rake_commands(s) -> list[Node]:
    if "task" not in s.code:
        return []
    out: list[Node] = []
    # track active namespace blocks by offset
    ns_spans: list[tuple[int, int, str]] = []
    for kw, a, after, b, _ in ruby_blocks(s.code):
        if kw == "do":
            ls = s.code.rfind("\n", 0, a) + 1
            nm = _RAKE_NS.match(s.nc, ls)
            if nm:
                ns_spans.append((a, b, nm.group(1) or nm.group(3)))
    lines = s.nc.splitlines(keepends=True)
    pos = 0
    pending_doc = ""
    for line in lines:
        dm = _RAKE_DESC.match(line)
        if dm:
            pending_doc = dm.group(1) or dm.group(2) or ""
            pos += len(line)
            continue
        tm = _RAKE_TASK.match(line)
        if tm and s.code[pos:pos + len(line)].lstrip().startswith("task"):
            tname = tm.group(1) or tm.group(3)
            prefix = ":".join(ns for lo, hi, ns in ns_spans if lo < pos < hi)
            full = f"{prefix}:{tname}" if prefix else tname
            out.append(Node(Kind.COMMAND, full, doc=pending_doc))
            pending_doc = ""
        elif line.strip() and not line.lstrip().startswith("#"):
            pending_doc = ""
        pos += len(line)
    return unique(out)


def _extract(src: SourceFile) -> list[Node]:
    if not any(k in src.data for k in (b"Thor", b"OptionParser", b"task ")):
        return []
    try:
        s = scan(textio.decode_outside(src.data), "ruby")
        nodes = _commands(s) + _optparser_commands(s, src.path) + _rake_commands(s)
        return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                for n in unique(nodes)]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class RubyCliExtractor:
    name: ClassVar[str] = "rubycli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith((".rb", ".rake", "Thorfile", "Rakefile"))

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
