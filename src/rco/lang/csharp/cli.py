"""CLI commands and flags for CommandLineParser verbs and System.CommandLine (tree-contract section 6).

Read from one file, nothing compiled or run. A class marked `[Verb("serve", HelpText = "...")]`
is a COMMAND named by the verb; its `[Option('p', "port")]` properties are FLAG children
(`--port` with short `-p`) and `[Value(0, MetaName = "src")]` ones are named by MetaName.
With System.CommandLine, `new Command("serve", "...")` is a COMMAND, `new Option<int>("--port")`
(or an array of aliases) and `new Argument<string>("src")` are FLAG children of the command they
are added to (`serve.AddOption(port)`, `serve.Add(src)`, or listed in its initializer), and
`root.AddCommand(serve)` makes `root serve`. A `RootCommand` is named by its variable without
a Root or Command word. A file that names none of these gives no nodes.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Kind, Node, SourceFile
from rco.lang.cmdtext import kebab, split_commas, strings, unique
from rco.lang.engine import find_open, match_brace, match_paren, scan

_VERB = re.compile(r"\[\s*Verb\s*\(")
_OPT = re.compile(r"\[\s*(Option|Value)\s*\(")
_HELP = re.compile(r"\bHelpText\s*=\s*\"((?:\\.|[^\"\\])*)\"")
_META = re.compile(r"\bMetaName\s*=\s*\"((?:\\.|[^\"\\])*)\"")
_CLASS = re.compile(r"\bclass\s+(\w+)")
_PROP = re.compile(r"(\w+)\s*(?:\{|;|=)")
_CHAR = re.compile(r"'(\w)'")
_CMD = re.compile(r"\bnew\s+(RootCommand|Command)\s*\(")
_OPTION = re.compile(r"\bnew\s+(Option|Argument)(?:<[^>()]*>)?\s*\(")
_WIRE = re.compile(r"\b(\w+)\s*\.\s*(AddOption|AddArgument|AddCommand|AddGlobalOption|Add)\s*\(\s*(\w+)\s*\)")


def _args(s, open_paren: int) -> tuple[str, int]:
    close = match_paren(s.code, open_paren)
    return (s.nc[open_paren + 1:close] if close > open_paren else ""), close


def _verbs(s) -> list[Node]:
    out: list[Node] = []
    for m in _VERB.finditer(s.code):
        inner, close = _args(s, m.end() - 1)
        names = strings(inner)
        o = find_open(s.code, close, stops=";")
        cls = _CLASS.search(s.code, close, o if o > 0 else len(s.code))
        if o < 0 or cls is None:
            continue
        end = match_brace(s.code, o)
        help_ = _HELP.search(inner)
        name = names[0] if names else kebab(cls.group(1))
        flags: list[Node] = []
        for om in _OPT.finditer(s.code, o, end):
            a, ac = _args(s, om.end() - 1)
            flag = _flag(om.group(1), a, s.code[ac:ac + 200])
            if flag:
                flags.append(flag)
        out.append(Node(Kind.COMMAND, name, doc=help_.group(1) if help_ else "", children=tuple(unique(flags))))
    return out


def _flag(kind: str, inner: str, after: str) -> Node | None:
    """The FLAG of one Option or Value attribute; after is the code that follows its parens."""
    help_ = _HELP.search(inner)
    doc = help_.group(1) if help_ else ""
    if kind == "Value":
        meta = _META.search(inner)
        pm = _PROP.search(after.split("]", 1)[-1])
        name = meta.group(1) if meta else (kebab(pm.group(1)) if pm else "")
        return Node(Kind.FLAG, name, doc=doc) if name else None
    parts = split_commas(inner)
    short = ""
    long = ""
    for p in parts:
        cm = _CHAR.fullmatch(p)
        if cm and not short:
            short = "-" + cm.group(1)
        elif p.startswith('"') and not long:
            long = "--" + strings(p)[0]
    if not long and not short:
        return None
    attrs = (("short", short),) if short and long else ()
    return Node(Kind.FLAG, long or short, doc=doc, attrs=attrs)


def _var_of(s, m) -> str:
    """The variable a creation at m is assigned to (`var x = new ...`), else empty."""
    lo = max(s.code.rfind(c, 0, m.start()) for c in ";{}") + 1
    vm = re.search(r"(\w+)\s*=\s*$", s.code[lo:m.start()])
    return vm.group(1) if vm else ""


def _system_commandline(s) -> list[Node]:
    cmds: dict[str, dict] = {}
    opts: dict[str, Node] = {}
    for m in _OPTION.finditer(s.code):
        var = _var_of(s, m)
        inner, close = _args(s, m.end() - 1)
        parts = split_commas(inner)
        names = strings(parts[0]) if parts else []
        dashed = [n for n in names if n.startswith("-")]
        doc = next((strings(p)[0] for p in parts[1:] if strings(p) and not strings(p)[0].startswith("-")), "")
        if m.group(1) == "Option" and dashed:
            long = next((n for n in dashed if n.startswith("--")), dashed[0])
            short = next((n for n in dashed if not n.startswith("--")), "")
            node = Node(Kind.FLAG, long, doc=doc, attrs=(("short", short),) if short and short != long else ())
        elif m.group(1) == "Argument" and names:
            node = Node(Kind.FLAG, names[0], doc=doc)
        else:
            continue
        if var:
            opts[var] = node
    for m in _CMD.finditer(s.code):
        var = _var_of(s, m)
        inner, close = _args(s, m.end() - 1)
        names = strings(inner)
        root = m.group(1) == "RootCommand"
        if root:
            name = re.sub(r"(?i)^root|command$|cmd$", "", var).strip("_") or "root"
            name = name.lower()
            doc = names[0] if names else ""
        else:
            name = names[0] if names else ""
            doc = names[1] if len(names) > 1 else ""
        if not name:
            continue
        members: list[str] = []
        k = close + 1
        while k < len(s.code) and s.code[k] in " \t\r\n":
            k += 1
        if k < len(s.code) and s.code[k] == "{" and var:
            end = match_brace(s.code, k)
            for part in split_commas(s.code[k + 1:end]):
                if re.fullmatch(r"\w+", part):
                    members.append(part)
        cmds[var or f"@{m.start()}"] = {"name": name, "doc": doc, "members": members, "parent": ""}
    for m in _WIRE.finditer(s.code):
        owner, how, member = m.group(1), m.group(2), m.group(3)
        if owner not in cmds:
            continue
        if member in cmds and how in ("AddCommand", "Add"):
            cmds[member]["parent"] = owner
        elif member in opts or how != "AddCommand":
            cmds[owner]["members"].append(member)
    out: list[Node] = []
    for var, c in cmds.items():
        chain, cur, guard = [c["name"]], c["parent"], 0
        while cur in cmds and guard < 8:
            chain.append(cmds[cur]["name"])
            cur, guard = cmds[cur]["parent"], guard + 1
        flags = [opts[v] for v in c["members"] if v in opts]
        out.append(Node(Kind.COMMAND, " ".join(reversed(chain)), doc=c["doc"], children=tuple(unique(flags))))
    return out


def _extract(src: SourceFile) -> list[Node]:
    data = src.data
    if not any(k in data for k in (b"Verb", b"CommandLine", b"Command(")):
        return []
    try:
        s = scan(textio.decode_outside(src.data), "csharp")
        nodes = unique(_verbs(s) + _system_commandline(s))
        return [Node(n.kind, n.name, src.path, doc=n.doc, attrs=n.attrs, children=n.children) for n in nodes]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class CSharpCliExtractor:
    name: ClassVar[str] = "csharpcli"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".cs")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
