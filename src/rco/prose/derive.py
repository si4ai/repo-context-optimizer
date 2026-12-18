"""Derived prose: deterministic text from extracted facts, never from a model.

Used where nothing can be mined (no docstring, no leading comment, no
README). Two levels:

- symbol_doc: one line for a function, method or class with no doc, from
  its name, signature, the in-repo names it calls, and its in-repo callers.
- module_prose: one line for a Forest entry with no mined prose, from the
  names its Tree defines and what it owns.

Every name derived text cites comes from the Tree or the call index, so
the name-in-Tree check holds. Same inputs, same bytes.
"""
from __future__ import annotations

import ast
import re
import warnings
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath
from typing import Iterable, Mapping

from rco.core import textio
from rco.core.forest_model import PROSE_CAP
from rco.lang.engine import find_open, match_brace, scan
from rco.core.model import CONTAINERS, Kind, Node, Tree
from rco.prose.mine import cap
from rco.registry import DOTTED, dotted_index, is_dotted, lang_of, nocase, package_of, pick

DERIVED_PROMPT_VERSION = "derived/1"
LIST_MAX = 4  # names per list before "+N more"
_FN_KINDS = (Kind.FUNCTION, Kind.METHOD)
_DOC_KINDS = (Kind.CLASS, Kind.FUNCTION, Kind.METHOD)
_KW = {"if", "for", "while", "switch", "catch", "return", "function", "typeof", "new", "await",
       "yield", "super", "this", "sizeof", "match", "loop", "fn", "func", "go", "defer", "select",
       "elif", "case", "do", "else", "in", "of", "delete", "void", "throw", "with", "not", "and",
       "or", "print", "len", "make", "append", "Some", "Ok", "Err", "None", "Box", "Vec", "String",
       "panic", "assert", "echo", "local", "export", "test", "set", "unset", "shift"}


# ------------------------------------------------------------ words and signatures

def name_words(name: str) -> str:
    """`build_map` -> "Build map"; `getJobById` -> "Get job by id"; `Install-Tools` -> "Install tools"."""
    base = name.strip("_$#")
    parts = re.split(r"[_\-\s.]+", base)
    words: list[str] = []
    for p in parts:
        words += [w for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z0-9]+|[A-Z]", p) if w]
    if not words:
        return name
    out = [w if (w.isupper() and len(w) > 1) else w.lower() for w in words]
    out[0] = out[0][:1].upper() + out[0][1:]
    return " ".join(out)


def _split_top(s: str) -> list[str]:
    out, d, cur = [], 0, []
    for ch in s:
        if ch in "([{<":
            d += 1
        elif ch in ")]}>":
            d -= 1
        if ch == "," and d == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        out.append("".join(cur))
    return [x.strip() for x in out if x.strip()]


def params_and_return(sig: str) -> tuple[list[str], str]:
    """Parameter names and the return type text from a sig, best effort."""
    s = sig.strip()
    if s.startswith("<") or s.startswith("["):  # type parameters
        d = 0
        for i, ch in enumerate(s):
            d += ch in "<[" and 1 or (-1 if ch in ">]" else 0)
            if d == 0:
                s = s[i + 1:].lstrip()
                break
    if not s.startswith("("):
        return [], ""
    d, end = 0, len(s)
    for i, ch in enumerate(s):
        if ch == "(":
            d += 1
        elif ch == ")":
            d -= 1
            if d == 0:
                end = i
                break
    names = []
    for p in _split_top(s[1:end]):
        p = re.sub(r"^\[[^\]]*\]\s*", "", p)  # PowerShell [type]$name
        m = re.match(r"[*&\s]*(?:mut\s+)?\$?([A-Za-z_][\w]*)", p)
        if not m:
            continue
        n = m.group(1)
        if n in ("self", "cls", "this", "mut") or p.strip() in ("*", "/"):
            continue
        names.append(n)
    rest = s[end + 1:].strip()
    rest = re.sub(r"\s+where\s.*$", "", rest)
    ret = ""
    if rest.startswith("->"):
        ret = rest[2:].strip()
    elif rest.startswith(":"):
        ret = rest[1:].strip()
    elif rest and not rest.startswith(("{", "=")):
        ret = rest  # Go: (args) T or (args) (T, error)
    if ret in ("None", "void", "()", "Unit"):
        ret = ""
    return names, ret


def _names(xs: Iterable[str], limit: int = LIST_MAX, keep_order: bool = False) -> str:
    xs = list(dict.fromkeys(xs)) if keep_order else sorted(set(xs))
    shown = ", ".join(xs[:limit])
    return shown + (f" (+{len(xs) - limit} more)" if len(xs) > limit else "")


def _counted(word: str, xs: Iterable[str]) -> str:
    xs = set(xs)
    return f"{word}{'' if len(xs) == 1 else 's'} {_names(xs, 3)}"


def symbol_doc(n: Node, calls: Iterable[str] = (), callers: Iterable[str] = ()) -> str:
    """One deterministic line for a symbol from its name, signature, calls and callers."""
    bits = [name_words(n.name) + "."]
    if n.kind in _FN_KINDS:
        params, ret = params_and_return(n.sig)
        if params:
            bits.append(f"Takes {_names(params, 6, keep_order=True)}.")
        if ret:
            bits.append(f"Returns {ret}.")
    elif n.kind is Kind.CLASS:
        kind = dict(n.attrs).get("kind", "class")
        members = [c.name for c in n.children if c.kind in _FN_KINDS]
        fields = [c.name for c in n.children if c.kind is Kind.FIELD]
        if n.sig and kind in ("class", "struct", "trait", "interface"):
            bases = re.sub(r"^[(<\[].*?[)>\]]\s*", "", n.sig) if n.sig[:1] in "<[" else n.sig
            if bases.strip("()"):
                bits.append(f"{kind.capitalize()} over {bases.strip('()')}.")
        if fields:
            bits.append(f"Fields {_names(fields)}.")
        if members:
            bits.append(f"Methods {_names(members)}.")
    calls = sorted(set(calls) - {n.name})
    if calls:
        bits.append(f"Calls {_names(calls)}.")
    callers = sorted(set(callers))
    if callers:
        bits.append(f"Called by {_names(callers, 3)}.")
    return cap(" ".join(bits), PROSE_CAP)


def module_prose(tree: Tree, commands: Iterable[str] = (), tables: Iterable[str] = (),
                 routes: Iterable[str] = ()) -> str:
    """One deterministic line for a module from what its Tree defines and owns; "" if empty."""
    classes, funcs, consts = set(), set(), set()
    langs: set[str] = set()

    def visit(n: Node) -> None:
        if n.kind in CONTAINERS:
            langs.add(dict(n.attrs).get("lang", DOTTED.name) if n.kind is Kind.SRCMODULE else DOTTED.name)
            for c in n.children:
                visit(c)
        elif n.kind is Kind.CLASS:
            classes.add(n.name)
        elif n.kind is Kind.FUNCTION:
            funcs.add(n.name)
        elif n.kind is Kind.CONSTANT:
            consts.add(n.name)

    for top in tree.nodes:
        visit(top)
    bits = []
    if classes:
        bits.append(_counted("type", classes))
    if funcs:
        bits.append(_counted("function", funcs))
    if not bits and consts:
        bits.append(_counted("constant", consts))
    owned = []
    for label, xs in (("command", commands), ("table", tables), ("route", routes)):
        xs = list(xs)
        if xs:
            owned.append(_counted(label, xs))
    if not bits and not owned:
        return ""
    lead = ("Defines " + "; ".join(bits) + ".") if bits else ""
    own = ("Owns " + "; ".join(owned) + ".") if owned else ""
    lang = f" ({', '.join(sorted(langs))})" if len(langs) > 1 else ""
    return cap((lead + lang + " " + own).strip(), PROSE_CAP)


# ------------------------------------------------------------ call index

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
            body = s.code[o + 1:match_brace(s.code, o)]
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
                             code=(__name__,))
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
                              one, code=(__name__,))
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


def with_derived_docs(t: Tree, idx: CallIndex) -> Tree:
    """Copy of t where every class, function and method with no doc gets a derived one.

    A derived doc is marked with the attr derived_doc=1. Docs already present are kept.
    """
    def rec(path: str, prefix: str, n: Node) -> Node:
        child_prefix = "" if n.kind in CONTAINERS else (
            prefix + n.name + "." if n.kind is Kind.CLASS else prefix)
        kids = tuple(rec(path, child_prefix, c) for c in n.children)
        n = replace(n, children=kids)
        if n.kind in _DOC_KINDS and not n.doc:
            qn = prefix + n.name
            text = symbol_doc(n, idx.calls.get((path, qn), ()), idx.callers.get((path, qn), ()))
            n = replace(n, doc=text, attrs=tuple(sorted(n.attrs + (("derived_doc", "1"),))))
        return n

    return replace(t, nodes=tuple(rec(top.path, "", top) for top in t.nodes))
