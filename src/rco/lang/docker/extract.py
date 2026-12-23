"""Code contract for Dockerfiles and Compose files (rco.lang.common has the shape).

Dockerfile: an ARG before the first FROM is a CONSTANT. Each FROM is a
CLASS (kind stage) named by its `AS` name, else `stage0`, `stage1`, ...,
with the base image (or the earlier stage) as its sig and `base` attr.
Inside a stage: ARG and ENV are CONSTANT nodes, ENTRYPOINT, CMD and
HEALTHCHECK are FUNCTION nodes with their command as sig, and COPY, ADD,
RUN, WORKDIR, USER, EXPOSE and VOLUME are FIELD nodes named by the
instruction and its first words (a copy's destination is its sig, `--from`
its `from` attr). The first node of a name wins.

Compose: each service is a CLASS (kind service) with its image or build
context as sig, and FIELD nodes `image`, `build` (context, dockerfile,
target), `depends_on`, `env_file` and `extends`. Top-level `include` is a
FIELD of the file.
"""
from __future__ import annotations

from typing import ClassVar

from rco.core.model import Kind, Node, SourceFile
from rco.lang.common import VALUE_MAX, _container, _text
from rco.lang.engine import Scan, doc_before, norm, scan
from rco.lang.docker.parse import flags, instructions, is_compose, is_docker, pairs, yaml_load

LANG = "docker"
_FUNCS = ("ENTRYPOINT", "CMD", "HEALTHCHECK")
_FIELDS = ("COPY", "ADD", "RUN", "WORKDIR", "USER", "EXPOSE", "VOLUME")
NAME_MAX = 60


class DockerExtractor:
    name: ClassVar[str] = "docker"
    version: ClassVar[str] = "2"

    def claims(self, path: str) -> bool:
        return is_docker(path)

    def extract(self, src: SourceFile) -> list[Node]:
        text = _text(src)
        # the header doc skips parser directives (`# syntax=...`)
        lines = text.split("\n")
        k = 0
        while k < len(lines) and lines[k].lstrip().startswith("#") and "=" in lines[k] \
                and lines[k].lstrip("# \t").split("=", 1)[0].strip().isalpha():
            k += 1
        s = scan("\n" * k + "\n".join(lines[k:]), "sh")
        if is_compose(src.path):
            kids, attrs = _compose(text), [("format", "compose")]
        else:
            kids, attrs = _dockerfile(text, s), [("format", "dockerfile")]
        return _container(src, LANG, s, kids, attrs)


def _uniq(nodes: list[Node]) -> tuple[Node, ...]:
    seen: set[tuple[Kind, str]] = set()
    out = []
    for n in nodes:
        if (n.kind, n.name) not in seen:
            seen.add((n.kind, n.name))
            out.append(n)
    return tuple(out)


def _short(s: str, limit: int = NAME_MAX) -> str:
    return norm(s, limit=limit)


def _dockerfile(text: str, s: Scan) -> list[Node]:
    starts = [0]
    for i, ch in enumerate(s.text):
        if ch == "\n":
            starts.append(i + 1)

    def doc(ins) -> str:
        """The `#` comment lines right above an instruction."""
        return doc_before(s, starts[ins.line - 1], own_line=True) if 0 < ins.line <= len(starts) else ""

    top: list[Node] = []
    stages: list[tuple[str, str, str, list[Node]]] = []  # name, base, doc, children
    names: set[str] = set()
    for ins in instructions(text):
        if ins.word == "FROM":
            opts, words = flags(ins.args)
            ref = words[0] if words else ""
            name = words[2] if len(words) >= 3 and words[1].lower() == "as" else f"stage{len(stages)}"
            stages.append((name, ref, doc(ins), []))
            names.add(name)
            continue
        if ins.word == "ARG" and not stages:
            for k, v in pairs(ins.args):
                top.append(Node(Kind.CONSTANT, k, doc=doc(ins),
                                attrs=(("kind", "arg"), ("value", _short(v, VALUE_MAX) or "..."))))
            continue
        if not stages:
            continue
        kids = stages[-1][3]
        if ins.word in ("ARG", "ENV"):
            for k, v in pairs(ins.args):
                kids.append(Node(Kind.CONSTANT, k, doc=doc(ins), attrs=(("kind", ins.word.lower()),
                                                                        ("value", _short(v, VALUE_MAX) or "..."))))
        elif ins.word in _FUNCS:
            kids.append(Node(Kind.FUNCTION, ins.word, sig=_short(ins.args, VALUE_MAX), doc=doc(ins)))
        elif ins.word in ("COPY", "ADD"):
            opts, words = flags(ins.args)
            if len(words) < 2:
                continue
            srcs, dest = words[:-1], words[-1]
            attrs = [("kind", ins.word.lower())]
            if opts.get("from"):
                attrs.append(("from", opts["from"]))
            kids.append(Node(Kind.FIELD, _short(f"{ins.word} {' '.join(srcs)}"), sig=_short(dest, VALUE_MAX),
                             doc=doc(ins), attrs=tuple(attrs)))
        elif ins.word in _FIELDS:
            kids.append(Node(Kind.FIELD, _short(f"{ins.word} {ins.args}"), doc=doc(ins),
                             attrs=(("kind", ins.word.lower()),)))
    out = list(top)
    for name, ref, stage_doc, kids in stages:
        attrs = [("base", ref), ("kind", "stage")]
        if ref in names and ref != name:
            attrs.append(("stage", "1"))  # FROM an earlier stage of this file
        out.append(Node(Kind.CLASS, name, sig=_short(ref, VALUE_MAX), doc=stage_doc, attrs=tuple(attrs),
                        children=_uniq(kids)))
    return list(_uniq(out))


def _words_of(v: object) -> list[str]:
    if isinstance(v, list):
        return [str(x) if not isinstance(x, dict) else str(x.get("path", "")) for x in v if x is not None]
    if isinstance(v, dict):
        return [str(k) for k in v]
    return [str(v)] if v not in (None, "") else []


def _compose(text: str) -> list[Node]:
    doc = yaml_load(text)
    if not isinstance(doc, dict):
        return []
    out: list[Node] = []
    inc = doc.get("include")
    if inc:
        out.append(Node(Kind.FIELD, "include", attrs=(("value", _short(", ".join(_words_of(inc)), VALUE_MAX)),)))
    services = doc.get("services")
    if not isinstance(services, dict):
        return out
    for name, svc in services.items():
        if not isinstance(svc, dict):
            continue
        kids: list[Node] = []
        image = svc.get("image")
        build = svc.get("build")
        if image:
            kids.append(Node(Kind.FIELD, "image", attrs=(("value", _short(str(image), VALUE_MAX)),)))
        ctx = ""
        if isinstance(build, dict):
            ctx = str(build.get("context") or ".")
            a = [("context", ctx)]
            for k in ("dockerfile", "target"):
                if build.get(k):
                    a.append((k, str(build[k])))
            kids.append(Node(Kind.FIELD, "build", attrs=tuple(a)))
        elif build:
            ctx = str(build)
            kids.append(Node(Kind.FIELD, "build", attrs=(("context", ctx),)))
        for key in ("depends_on", "env_file"):
            if svc.get(key):
                kids.append(Node(Kind.FIELD, key, attrs=(("value", _short(", ".join(_words_of(svc[key])),
                                                                            VALUE_MAX)),)))
        ext = svc.get("extends")
        if ext:
            v = f"{ext.get('file', '')}:{ext.get('service', '')}" if isinstance(ext, dict) else str(ext)
            kids.append(Node(Kind.FIELD, "extends", attrs=(("value", _short(v, VALUE_MAX)),)))
        sig = str(image) if image else (f"build {ctx}" if ctx else "")
        out.append(Node(Kind.CLASS, str(name), sig=_short(sig, VALUE_MAX), attrs=(("kind", "service"),),
                        children=_uniq(kids)))
    return list(_uniq(out))
