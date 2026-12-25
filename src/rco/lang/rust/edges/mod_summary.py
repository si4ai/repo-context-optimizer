from __future__ import annotations

import posixpath
from rco.core import textio
from rco.lang.engine import Scan, scan
from rco.core.modules import dir_of
from rco.core.reader import BaseReader

from .syntax import _RS_MOD, _RS_PATH_ATTR, _RS_EXTERN, _join, _rs_file, _inline, _stack
from .use_tree import _use_trees

def _scan_rs_summary(data: bytes) -> dict:
    """Per-file mod declarations and pub re-exports, depending only on the file's bytes."""
    s = scan(textio.decode_outside(data, strip_bom=True), "rust")
    blocks = _inline(s)
    decls: list[list] = []
    for m in _RS_MOD.finditer(s.code):
        stack = list(_stack(blocks, m.start()))
        inline = m.group(2) == "{"
        attr = None
        if not inline:
            am = _RS_PATH_ATTR.search(s.nc[max(0, m.start() - 400):m.start()])
            if am:
                attr = am.group(1)
        decls.append([stack, m.group(1), inline, attr])
    pub_externs: list[list] = []
    for m in _RS_EXTERN.finditer(s.code):
        if m.group("pub"):
            pub_externs.append([list(_stack(blocks, m.start())), m.group("name"), m.group("alias")])
    pub_uses: list[list] = []
    for pos, pub, leaves in _use_trees(s):
        if pub:
            pub_uses.append([list(_stack(blocks, pos)),
                             [[list(segs), glob, alias] for segs, glob, alias in leaves]])
    return {"decls": decls, "pub_externs": pub_externs, "pub_uses": pub_uses}


class _RustSummaryReader(BaseReader):
    """Per-file Rust mod declarations and pub re-exports, kept by blob id (card 1603)."""

    name = "rust_mod_summary"
    code = ("rco.lang.rust.edges", "rco.lang.engine")

    def build(self, path: str, data: bytes, **ctx) -> object:
        return _scan_rs_summary(data)


def _decls_from_summary(path: str, child_dir: str, summary: dict, paths: frozenset[str]
                        ) -> list[tuple[tuple[str, ...], str | None, str]]:
    out = []
    for stack_l, name, inline, attr in summary["decls"]:
        stack = tuple(stack_l)
        d = "/".join([child_dir, *stack]) if child_dir != "." else "/".join(stack) or "."
        mp = stack + (name,)
        if inline:
            out.append((mp, None, _join(d, name)))
            continue
        if attr is not None:
            base = dir_of(path) if not stack else d
            t = posixpath.normpath(_join(base, attr))
            if t in paths:  # a #[path] file keeps its children beside it, as mod.rs does
                out.append((mp, t, dir_of(t)))
            continue
        t = _rs_file(_join(d, name), paths)
        if t:
            out.append((mp, t, dir_of(t) if t.endswith("/mod.rs") else _join(d, name)))
    return out
