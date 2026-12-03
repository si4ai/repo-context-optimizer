"""Code contract for Terraform and OpenTofu files (rco.lang.common has the shape).

Configuration (`.tf`, `.tofu`): each `variable` is a FIELD (kind variable)
with its type as sig and `default` (or `required`), `sensitive` and
`nullable` attrs, so `rco diff` shows an input that became required or
changed type. Each `output` is an EXPORT with its value as sig. Each
`module` call is a CLASS (kind module) with `source` and `version` attrs and
a FIELD per argument it passes. `resource` and `data` blocks are CLASS
nodes named by their address (`aws_s3_bucket.logs`, `data.aws_ami.base`),
with `count` / `for_each` / `provider` attrs when set. Each `locals` entry
is a CONSTANT. The `terraform` block gives a FIELD `required_version` and a
CONSTANT per `required_providers` entry (source and version). `provider`,
`moved`, `import`, `removed` and `check` blocks are FIELD nodes.

Tests (`*.tftest.hcl`): each `run` block is a FUNCTION with its `command`
as sig, and `module.source` as an attr when the run loads another module.
`variables`, `provider` and `mock_provider` blocks are FIELD nodes.

Variable files (`.tfvars`): each top-level attribute is a CONSTANT.

A value longer than one short line shows as `...`. The first node of a name
wins.
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core.model import Kind, Node, SourceFile
from rco.lang.common import VALUE_MAX, _container, _text
from rco.lang.engine import doc_before, norm
from rco.lang.terraform.parse import Block, attrs, blocks, is_test_file, is_tf, mask, unquote

LANG = "terraform"
_FIELD_BLOCKS = ("provider", "moved", "import", "removed", "check")
_META = ("count", "for_each", "provider", "depends_on", "source", "version", "providers", "lifecycle")


def _short(v: str) -> str:
    v = re.sub(r"\s+", " ", v.strip())
    return v if v and len(v) <= VALUE_MAX else "..."


class TerraformExtractor:
    name: ClassVar[str] = "terraform"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return is_tf(path) or is_test_file(path) or path.endswith(".tfvars")

    def extract(self, src: SourceFile) -> list[Node]:
        text = _text(src)
        s = mask(text)
        if is_test_file(src.path):
            kids, fmt = _test(s), "test"
        elif src.path.endswith(".tfvars"):
            kids, fmt = [Node(Kind.CONSTANT, k, attrs=(("value", _short(v)),))
                         for k, v in sorted(_top_attrs(s).items())], "tfvars"
        else:
            kids, fmt = _config(s), "config"
        return _container(src, LANG, s, _uniq(kids), [("format", fmt)])


def _uniq(nodes: list[Node]) -> list[Node]:
    seen: set[tuple[Kind, str]] = set()
    out = []
    for n in nodes:
        if (n.kind, n.name) not in seen:
            seen.add((n.kind, n.name))
            out.append(n)
    return out


def _top_attrs(s) -> dict[str, str]:
    """Attributes at the top level of a file (a .tfvars file)."""
    out: dict[str, str] = {}
    for m in re.finditer(r"(?m)^[ \t]*([A-Za-z_][\w-]*)[ \t]*=(?![=>])", s.code):
        if s.depth_at(m.start(1)) == 0:
            j = m.end()
            while j < len(s.code) and not (s.code[j] == "\n" and s.depth[j] == 0):
                j += 1
            out.setdefault(m.group(1), s.nc[m.end():j].strip())
    return out


def _doc(s, b: Block) -> str:
    return doc_before(s, b.start)


def _config(s) -> list[Node]:
    out: list[Node] = []
    for b in blocks(s):
        a = attrs(s, b)
        lab = b.labels
        if b.type == "variable" and lab:
            at = [("kind", "variable")]
            if "default" in a:
                at.append(("default", _short(a["default"])))
            else:
                at.append(("required", "1"))
            for k in ("sensitive", "nullable", "ephemeral"):
                if k in a:
                    at.append((k, _short(a[k])))
            out.append(Node(Kind.FIELD, lab[0], sig=_short(a.get("type", "any")) if "type" in a else "",
                            doc=_doc(s, b) or unquote(a.get("description", ""))[:VALUE_MAX],
                            attrs=tuple(sorted(at))))
        elif b.type == "output" and lab:
            at = [("kind", "output")] + [(k, _short(a[k])) for k in ("sensitive",) if k in a]
            out.append(Node(Kind.EXPORT, lab[0], sig=_short(a.get("value", "")),
                            doc=_doc(s, b) or unquote(a.get("description", ""))[:VALUE_MAX],
                            attrs=tuple(sorted(at))))
        elif b.type == "module" and lab:
            at = [("kind", "module"), ("source", _short(unquote(a.get("source", ""))))]
            if "version" in a:
                at.append(("version", _short(unquote(a["version"]))))
            kids = tuple(Node(Kind.FIELD, k) for k in sorted(a) if k not in _META)
            out.append(Node(Kind.CLASS, f"module.{lab[0]}", sig=_short(unquote(a.get("source", ""))),
                            doc=_doc(s, b), attrs=tuple(sorted(at)), children=kids))
        elif b.type in ("resource", "data", "ephemeral") and len(lab) >= 2:
            name = f"{lab[0]}.{lab[1]}" if b.type == "resource" else f"{b.type}.{lab[0]}.{lab[1]}"
            at = [("kind", b.type)] + [(k, _short(a[k])) for k in ("count", "for_each", "provider") if k in a]
            out.append(Node(Kind.CLASS, name, doc=_doc(s, b), attrs=tuple(sorted(at))))
        elif b.type == "locals":
            for k, v in a.items():
                out.append(Node(Kind.CONSTANT, f"local.{k}", attrs=(("kind", "local"), ("value", _short(v)))))
        elif b.type == "terraform":
            if "required_version" in a:
                out.append(Node(Kind.FIELD, "required_version",
                                attrs=(("value", _short(unquote(a["required_version"]))),)))
            for rp in blocks(s, b.open + 1, b.end - 1):
                if rp.type != "required_providers":
                    continue
                for k, v in attrs(s, rp).items():
                    out.append(Node(Kind.CONSTANT, f"provider.{k}", attrs=(("kind", "required_provider"),
                                                                             ("value", _short(v)))))
        elif b.type in _FIELD_BLOCKS:
            name = " ".join((b.type, *lab)) if lab else b.type
            at = [("kind", b.type)]
            if b.type == "provider" and "alias" in a:
                name += " " + unquote(a["alias"])
            out.append(Node(Kind.FIELD, norm(name, limit=60), attrs=tuple(at)))
    return out


def _test(s) -> list[Node]:
    out: list[Node] = []
    for b in blocks(s):
        a = attrs(s, b)
        if b.type == "run" and b.labels:
            at = [("kind", "run")]
            for mb in blocks(s, b.open + 1, b.end - 1):
                if mb.type == "module":
                    src = attrs(s, mb).get("source")
                    if src:
                        at.append(("module", _short(unquote(src))))
            out.append(Node(Kind.FUNCTION, b.labels[0], sig=_short(a.get("command", "apply")),
                            doc=_doc(s, b), attrs=tuple(sorted(at))))
        elif b.type in ("variables", "provider", "mock_provider", "override_module", "override_resource",
                        "override_data"):
            name = " ".join((b.type, *b.labels))
            out.append(Node(Kind.FIELD, norm(name, limit=60), attrs=(("kind", b.type),)))
    return out
