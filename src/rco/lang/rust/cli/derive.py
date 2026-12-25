from __future__ import annotations

from rco.lang.engine import (doc_before, find_open, line_starts, match_brace, match_paren,
                             scan)
from rco.core.model import Kind, Node, SourceFile

from .attrs import _STRUCT, _ENUM, _FIELD, _VARIANT, _IDENT, _doc_anchor, _attr_list, _derive_kinds, _command_meta, _struct_fields, _variant_body_flags

def _derive_commands(s) -> list[Node]:
    parsers: list[tuple[str, str, str, int, int]] = []  # typ, name, doc, body_open, field_close
    subs: dict[str, list[tuple[str, str, list[Node]]]] = {}  # enum typ -> (cmd, doc, flags)
    typ_flags: dict[str, list[Node]] = {}  # Args structs
    sub_field: dict[str, str] = {}  # parser typ -> enum typ

    for k in line_starts(s, 0, len(s.code), 0):
        sm = _STRUCT.match(s.code, k)
        if not sm:
            continue
        lo = _doc_anchor(s, k)
        if "Args" not in _derive_kinds(s, lo, sm.end()):
            continue
        o = find_open(s.code, sm.end(), stops=";")
        if o >= 0:
            typ_flags[sm.group(1)] = _struct_fields(s, o)

    for k in line_starts(s, 0, len(s.code), 0):
        sm = _STRUCT.match(s.code, k) or _ENUM.match(s.code, k)
        if not sm:
            continue
        typ = sm.group(1)
        is_enum = bool(_ENUM.match(s.code, k))
        lo = _doc_anchor(s, k)
        kinds = _derive_kinds(s, lo, sm.end())
        if not kinds:
            continue
        o = find_open(s.code, sm.end(), stops=";")
        if o < 0:
            continue
        close = match_brace(s.code, o)
        doc = doc_before(s, lo)
        if "Args" in kinds and not is_enum:
            typ_flags[typ] = _struct_fields(s, o)
        if "Parser" in kinds and not is_enum:
            name, about = _command_meta(s, lo, sm.end(), typ)
            doc = about or doc
            parsers.append((typ, name, doc, o, close))
            # which field is the subcommand?
            d = s.depth_at(o) + 1
            for fk in line_starts(s, o + 1, close, d):
                attrs = _attr_list(s, _doc_anchor(s, fk), close)
                if any(an in ("command", "clap") and "subcommand" in inner
                       for an, inner in attrs):
                    fm = _FIELD.search(s.code[fk:close])
                    if fm:
                        # type after colon
                        after = s.nc[fk + fm.end():close]
                        tm = _IDENT.match(after.strip())
                        if tm:
                            sub_field[typ] = tm.group(0)
        if "Subcommand" in kinds and is_enum:
            variants: list[tuple[str, str, list[Node]]] = []
            d = s.depth_at(o) + 1
            for vk in line_starts(s, o + 1, close, d):
                line = s.code[vk:s.code.find("\n", vk) if s.code.find("\n", vk) >= 0 else close]
                if line.lstrip().startswith("#["):
                    continue
                vm = _VARIANT.search(line)
                if not vm or not vm.group(1)[:1].isupper():
                    continue
                vlo = _doc_anchor(s, vk)
                vname, about = _command_meta(s, vlo, vk + vm.end(), vm.group(1))
                vdoc = about or doc_before(s, vlo)
                flags = _variant_body_flags(s, vk, typ_flags)
                variants.append((vname, vdoc, flags))
            subs[typ] = variants

    # attach Args now that typ_flags is full (second pass for tuple variants)
    for typ, variants in list(subs.items()):
        fixed = []
        for vname, vdoc, flags in variants:
            if not flags:
                # try again? already used typ_flags at first pass; typ_flags may have been
                # filled after the enum if Args comes later. Re-scan later below.
                pass
            fixed.append((vname, vdoc, flags))
        subs[typ] = fixed

    # if enum was before Args, refill tuple-variant flags
    # re-walk enums? simpler: if a variant has no flags, leave it; second fill:
    # We need the enum source positions. Skip: put typ_flags collection first by two-pass.

    out: list[Node] = []
    used_enums: set[str] = set()
    for typ, name, doc, o, close in parsers:
        flags = _struct_fields(s, o)
        enum_typ = sub_field.get(typ)
        out.append(Node(Kind.COMMAND, name, doc=doc, children=tuple(flags)))
        if enum_typ and enum_typ in subs:
            used_enums.add(enum_typ)
            for vname, vdoc, vflags in subs[enum_typ]:
                out.append(Node(Kind.COMMAND, f"{name} {vname}", doc=vdoc,
                                children=tuple(vflags)))
    for typ, variants in subs.items():
        if typ in used_enums:
            continue
        for vname, vdoc, vflags in variants:
            out.append(Node(Kind.COMMAND, vname, doc=vdoc, children=tuple(vflags)))
    return out
