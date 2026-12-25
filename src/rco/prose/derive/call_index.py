from __future__ import annotations

import ast
import re
import warnings
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath
from typing import Iterable, Mapping
from rco.core import textio
from rco.lang.engine import find_open, match_brace, scan
from rco.core.model import CONTAINERS, Kind, Node, Tree
from rco.registry import DOTTED, dotted_index, is_dotted, lang_of, nocase, package_of, pick

from .words import _DOC_KINDS, _KW

Sym = tuple[str, str]  # (path, qualname)


_WORD = re.compile(r"\w+", re.ASCII)


_WORDS = re.compile(rb"\w+")


@dataclass
class CallIndex:
    """calls[sym] = labels of in-repo symbols it calls; callers[sym] = labels that call it."""

    calls: dict[Sym, set[str]] = field(default_factory=dict)
    callers: dict[Sym, set[str]] = field(default_factory=dict)


def _label(path: str, qn: str) -> str:
    return f"{PurePosixPath(path).name}:{qn}"


def _imp(st: ast.AST) -> tuple:
    """An import statement as plain data: what bind() needs, nothing else."""
    if isinstance(st, ast.Import):
        return ("import", tuple((a.name, a.asname) for a in st.names))
    return ("from", st.level, st.module, tuple((a.name, a.asname) for a in st.names))


def _py_call_facts(path: str, data: bytes) -> tuple | None:
    """What _py_calls reads from a file, as plain data; None when it does not parse.

    (top-level imports, ((qualname, class, imports in it, call shapes), ...)).
    A call shape is ("name", id) or ("attr", receiver, attr). It depends only
    on the file's bytes, so a replay run caches it (rco.core.memo).
    """
    def compute() -> tuple | None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(data, filename=path)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return None
        top: list[tuple] = []
        for st in tree.body:
            if not isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for x in ast.walk(st):
                    if isinstance(x, (ast.Import, ast.ImportFrom)):
                        top.append(_imp(x))

        def facts(fn: ast.AST, qn: str, cls: str) -> tuple:
            imps: list[tuple] = []
            calls: list[tuple] = []
            for x in ast.walk(fn):
                if isinstance(x, ast.Call):
                    f = x.func
                    if isinstance(f, ast.Name):
                        calls.append(("name", f.id))
                    elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                        calls.append(("attr", f.value.id, f.attr))
                elif isinstance(x, (ast.Import, ast.ImportFrom)):
                    imps.append(_imp(x))
            return (qn, cls, tuple(imps), tuple(calls))

        fns: list[tuple] = []
        for st in tree.body:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fns.append(facts(st, st.name, ""))
            elif isinstance(st, ast.ClassDef):
                for m in st.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        fns.append(facts(m, f"{st.name}.{m.name}", st.name))
        return (tuple(top), tuple(fns))
    def disk() -> tuple | None:
        from rco import extract
        from rco.store.facts import active as facts_active, cached_layer, layer_key
        import hashlib
        if facts_active() is None:
            return compute()
        key = layer_key("py_call_facts", path, hashlib.sha256(data).hexdigest(),
                        [list(p) for p in extract.versions()])
        return cached_layer("py_call_facts", key, compute)

    from rco.core import memo
    return memo.cached("py_call_facts", (path, data), disk)


def _py_calls(path: str, data: bytes, defs: Mapping[str, set[str]],
              index: Mapping[str, str]) -> dict[str, set[Sym]]:
    """qualname -> resolved in-repo callees, for top-level functions and methods.

    Resolved: a bare name defined in the same file or brought in by
    `from X import name`; `mod.name()` where mod is an imported in-repo
    module; `self.m()` and `cls.m()` within the same class. A method call
    on any other receiver is not resolved, so it is not counted.
    """
    got_facts = _py_call_facts(path, data)
    if got_facts is None:
        return {}
    top, fns = got_facts
    file_names: dict[str, Sym] = {n: (path, n) for n in defs.get(path, set()) if "." not in n}
    file_mods: dict[str, str] = {}

    def bind(st: tuple, names: dict[str, Sym], mods: dict[str, str]) -> None:
        if st[0] == "import":
            for name, asname in st[1]:
                hit = index.get(name)
                if hit and (asname or "." not in name):
                    mods[asname or name] = hit
            return
        _, level, module, aliases = st
        if level:
            pkg = package_of(path)
            up = level - 1
            if up > len(pkg):
                return
            base = pkg[: len(pkg) - up] + ((module or "").split(".") if module else [])
        else:
            base = (module or "").split(".")
        for name, asname in aliases:
            local = asname or name
            sub = index.get(".".join(base + [name]))
            if sub:
                mods[local] = sub
                continue
            src = index.get(".".join(base)) if base and base != [""] else None
            if src and name in defs.get(src, set()):
                names[local] = (src, name)

    for st in top:
        bind(st, file_names, file_mods)

    out: dict[str, set[Sym]] = {}
    for qn, cls, imps, calls in fns:
        # imports inside the function count for its own calls
        names, mods = dict(file_names), dict(file_mods)
        for st in imps:
            bind(st, names, mods)
        got: set[Sym] = set()
        for c in calls:
            if c[0] == "name":
                if c[1] in names:
                    got.add(names[c[1]])
                continue
            _, recv, attr = c
            if recv in ("self", "cls") and cls and f"{cls}.{attr}" in defs.get(path, set()):
                got.add((path, f"{cls}.{attr}"))
            elif recv in mods and attr in defs.get(mods[recv], set()):
                got.add((mods[recv], attr))
        out[qn] = got
    return out


def _alts(lang: str) -> tuple[str, ...]:
    return pick(lang).decls


def _src_calls(path: str, data: bytes, fn_names: Iterable[str]) -> dict[str, set[str]]:
    """qualname -> bare names called in its body (non-Python, best effort)."""
    lang = lang_of(path)
    if not lang or not _alts(lang):  # no declaration shapes (CSS): no call graph
        return {}
    names = tuple(sorted(set(fn_names)))

    def compute() -> dict[str, list[str]]:
        s = scan(textio.decode_outside(data, strip_bom=True), lang)
        rule = pick(lang).test_fns
        # recall-biased: a call inside a string interpolation (Swift `\(...)`) is a call
        names_code = s.code if rule is None or rule.names_code is None else rule.names_code(s)
        flags = re.M | (re.I if nocase(path) else 0)
        wanted = sorted({qn.rsplit(".", 1)[-1] for qn in names}, key=lambda x: (-len(x), x))
        if not wanted:
            return {}
        alt = "(?P<n>" + "|".join(re.escape(w) for w in wanted) + ")"
        rx = re.compile("|".join(f"(?:{a.replace('{n}', alt.replace('?P<n>', f'?P<n{i}>'))})"
                                 for i, a in enumerate(_alts(lang))),
                        flags)
        first: dict[str, int] = {}
        for m in rx.finditer(s.code):
            name = next(v for k, v in m.groupdict().items() if v is not None)
            first.setdefault(name, m.end())
        out: dict[str, list[str]] = {}
        for qn in sorted(set(names)):
            name = qn.rsplit(".", 1)[-1]
            if name not in first:
                continue
            o = find_open(s.code, first[name], stops=";")
            if o < 0:
                continue
            body = names_code[o + 1:match_brace(s.code, o)]
            out[qn] = sorted(pick(lang).calls(body) - _KW)
        return out

    from rco import extract
    from rco.store.facts import active as facts_active, cached_layer, layer_key
    import hashlib
    if facts_active() is None:
        raw = compute()
    else:
        key = layer_key("src_calls", path, hashlib.sha256(data).hexdigest(), list(names),
                        [list(p) for p in extract.versions()])
        raw = cached_layer("src_calls", key, compute)
    return {k: set(v) for k, v in raw.items()}


def _defs(tree: Tree) -> dict[str, set[str]]:
    """path -> qualnames of CLASS, FUNCTION and METHOD nodes (Class.method)."""
    out: dict[str, set[str]] = {}

    def rec(path: str, prefix: str, n: Node) -> None:
        if n.kind in _DOC_KINDS:
            out.setdefault(path, set()).add(prefix + n.name)
        child = "" if n.kind in CONTAINERS else (prefix + n.name + "." if n.kind is Kind.CLASS else prefix)
        for c in n.children:
            rec(path, child, c)

    for top in tree.nodes:
        rec(top.path, "", top)
    return out


def call_index(trees: Iterable[Tree], sources: Mapping[str, bytes],
               focus: Iterable[Tree] | None = None) -> CallIndex:
    """Calls and callers between the symbols the Trees define, resolved per language.

    With focus, only the calls of the focus Trees' symbols and their callers are
    complete; files that cannot mention a focus name are skipped (same result for
    those symbols, less work).
    """
    defs: dict[str, set[str]] = {}
    for t in trees:
        for path, qns in _defs(t).items():
            defs.setdefault(path, set()).update(qns)
    if focus is not None:
        fdefs: dict[str, set[str]] = {}
        for t in focus:
            for path, qns in _defs(t).items():
                fdefs.setdefault(path, set()).update(qns)
        names = sorted({q.rsplit(".", 1)[-1] for qs in fdefs.values() for q in qs})
        rx = re.compile(b"|".join(re.escape(textio.encode_outside(n)) for n in names)) if names else None

    from rco.core.sources import Sources
    from rco.prose import ProseReader
    blobs = isinstance(sources, Sources)

    def keep_set() -> set[str] | None:
        if focus is None:
            return None
        if blobs and rx is not None and all(_WORD.fullmatch(n) for n in names):
            # a name made of word bytes is in the text iff it is inside one of its word runs,
            # so each file's distinct runs, kept by blob id, answer any focus (card 1591)
            rest = [p for p in sources if p not in fdefs]
            words = sources.reader.like(ProseReader).per_file(
                "word_runs", sources, rest, lambda p: [p, sources.blob(p)],
                             lambda p, data: textio.decode_outside(b"\n".join(sorted(set(_WORDS.findall(data))))),
                             code=("rco.prose.derive",))
            return set(fdefs) & set(sources) | {p for p in rest
                                                if rx.search(textio.encode_outside(words[p])) is not None}
        return {p for p in sources
                if p in fdefs or (rx is not None and rx.search(sources[p]) is not None)}

    def build() -> dict:
        keep = keep_set()
        index = dotted_index(list(sources))
        # non-Python bare names resolve to the same file first, else to a unique definer
        by_name: dict[str, set[Sym]] = {}
        for path, qns in defs.items():
            if is_dotted(path):
                continue
            for qn in qns:
                if "." not in qn:
                    by_name.setdefault(qn, set()).add((path, qn))
        idx = CallIndex()
        todo = [p for p in sorted(sources) if p in defs and (keep is None or p in keep)]
        if blobs:  # each file's calls kept by its blob id and what resolving them reads (card 1591)
            import hashlib
            from rco.core.canon import canonical_json
            ctx = hashlib.sha256(canonical_json([[[p, sorted(q)] for p, q in sorted(defs.items())],
                                                 sorted(index.items())])).hexdigest()

            def one(p: str, data: bytes) -> list:
                if is_dotted(p):
                    return [[qn, sorted([list(c) for c in got])]
                            for qn, got in sorted(_py_calls(p, data, defs, index).items())]
                return [[qn, sorted(got)] for qn, got in sorted(_src_calls(p, data, list(defs[p])).items())]
            stored = sources.reader.like(ProseReader).per_file(
                "file_calls", sources, todo,
                              lambda p: [p, sources.blob(p), ctx if is_dotted(p) else sorted(defs[p])],
                              one, code=("rco.prose.derive",))
        for path in todo:
            if blobs:
                got_calls = stored[path]
                if is_dotted(path):
                    per = {qn: {(c[0], c[1]) for c in cs} for qn, cs in got_calls}
                else:
                    raw = {qn: set(ns) for qn, ns in got_calls}
            elif is_dotted(path):
                per = _py_calls(path, sources[path], defs, index)
            else:
                raw = _src_calls(path, sources[path], [q for q in defs[path]])
            if not is_dotted(path):
                per = {}
                for qn, names in raw.items():
                    got: set[Sym] = set()
                    for nm in names:
                        if nm in defs[path] and nm != qn.rsplit(".", 1)[-1]:
                            got.add((path, nm))
                        elif len(by_name.get(nm, ())) == 1:
                            got |= by_name[nm]
                    per[qn] = got
            for qn in sorted(per):
                got = {c for c in per[qn] if c != (path, qn)}
                idx.calls[(path, qn)] = {_label(*c) if c[0] != path else c[1] for c in got}
                for c in got:
                    idx.callers.setdefault(c, set()).add(_label(path, qn))
        return {
            "calls": [[list(k), sorted(v)] for k, v in sorted(idx.calls.items())],
            "callers": [[list(k), sorted(v)] for k, v in sorted(idx.callers.items())],
        }

    def load(obj: dict) -> CallIndex:
        idx = CallIndex()
        idx.calls = {(k[0], k[1]): set(v) for k, v in obj["calls"]}
        idx.callers = {(k[0], k[1]): set(v) for k, v in obj["callers"]}
        return idx

    from rco import extract
    from rco.store.facts import active as facts_active, cached_layer, layer_key, scope as facts_scope
    if facts_active() is None:
        with facts_scope():
            return call_index(trees, sources, focus)
    import hashlib
    from rco.core.sources import Sources
    if isinstance(sources, Sources):
        # blob ids of every file, the focus names and the defs: a stored index reads no file (card 1582)
        files_part: object = [sources.key(), None if focus is None else names]
    else:
        keep = keep_set()
        files = sorted(keep) if keep is not None else sorted(sources)
        files_part = [(p, hashlib.sha256(sources[p]).hexdigest()) for p in files if p in sources]
    key = layer_key(
        "call_index",
        files_part,
        [(p, sorted(q)) for p, q in sorted(defs.items())],
        [list(pair) for pair in extract.versions()],
    )
    return load(cached_layer("call_index", key, build))
