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


def _extract(src: SourceFile) -> list[Node]:
    if b"Thor" not in src.data:
        return []
    try:
        s = scan(textio.decode_outside(src.data), "ruby")
        return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children)
                for n in _commands(s)]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class RubyCliExtractor:
    name: ClassVar[str] = "rubycli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith((".rb", ".rake", "Thorfile"))

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
