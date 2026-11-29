"""Markdown rendering of a Map (deterministic; ends with a newline)."""
from __future__ import annotations

from dataclasses import dataclass

from rco.core import canon
from rco.core.model import Kind, Map, Node
from rco.registry import LANGUAGES

_PREFIX = {
    Kind.CLASS: "class ", Kind.FUNCTION: "def ", Kind.METHOD: "def ",
    Kind.COMMAND: "CLI: ", Kind.FLAG: "", Kind.TABLE: "table ", Kind.VIEW: "view ",
    Kind.INDEX: "index ", Kind.PROCEDURE: "procedure ", Kind.ROUTE: "route ",
}


# SRCMODULE lang attr -> the word before a function, from each language's spec
_FN_WORD = {k: v for lang in LANGUAGES for k, v in lang.fn_words.items()}


def node_line(n: Node, lang: str = "") -> str:
    if n.kind is Kind.PYMODULE:
        return f"module {n.name}"
    if n.kind is Kind.SRCMODULE:
        a = dict(n.attrs)
        return f"module {n.name} ({a.get('lang', '')})"
    if n.kind is Kind.FILE:
        extra = ",".join(f"{k}={v}" for k, v in n.attrs)
        return f"file {n.path or n.name}" + (f" ({extra})" if extra else "")
    if n.kind in (Kind.FIELD, Kind.CONSTANT, Kind.COLUMN):
        val = dict(n.attrs).get("value") or dict(n.attrs).get("default")
        s = f"{n.name}: {n.sig}" if n.sig else n.name
        return s + (f" = {val}" if val else "")
    if n.kind is Kind.EXPORT:
        return f"__all__ = {n.sig}" if n.name == "__all__" else f"{n.name} = {n.sig}"
    pre = _PREFIX.get(n.kind, "")
    if lang and n.kind in (Kind.FUNCTION, Kind.METHOD):
        pre = _FN_WORD.get(lang, pre)
    if lang and n.kind is Kind.CLASS:
        pre = dict(n.attrs).get("kind", "class") + " "
    if n.kind in (Kind.FUNCTION, Kind.METHOD) and dict(n.attrs).get("async") == "1":
        pre = "async " + pre if lang else "async def "
    if lang and n.kind is Kind.CLASS and n.sig and (n.sig[0] not in "<([" or n.sig.startswith("< ")):
        # "< Base" is a Ruby superclass; "<T>" a type parameter list
        return f"{pre}{n.name} {n.sig}"
    return f"{pre}{n.name}{n.sig}" if n.kind in (Kind.FUNCTION, Kind.METHOD, Kind.CLASS, Kind.PROCEDURE) \
        else f"{pre}{n.name}" + (f" {n.sig}" if n.sig else "")


def _lines(n: Node, depth: int, out: list[str], lang: str = "") -> None:
    out.append("  " * depth + node_line(n, lang))
    if n.kind is Kind.SRCMODULE:
        lang = dict(n.attrs).get("lang", "")
    for c in n.children:
        _lines(c, depth + 1, out, lang)


def map_markdown(m: Map) -> str:
    out = [f"# rco tree  (SHA={m.sha[:12]}, modules={len(m.trees)})", ""]
    for note in m.notes:
        out.append(f"note: {note}")
    for t in m.trees:
        out.append(f"## {t.module}  ({canon.tree_hash(t)[:19]})")
        for n in t.nodes:
            _lines(n, 0, out)
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


@dataclass(frozen=True)
class MapReport:
    """rco tree's report: the Map as canonical JSON or Markdown."""

    map: Map

    def to_obj(self) -> dict:
        return canon.map_to_obj(self.map)

    def to_markdown(self) -> str:
        return map_markdown(self.map)

    def exit_code(self):
        from rco.core.output import Exit
        return Exit.OK
