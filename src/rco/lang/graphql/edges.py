"""Import edges of one GraphQL file, and the graphql-codegen outputs (rules in rco.lang.graphql)."""
from __future__ import annotations

import posixpath
import re
from typing import Mapping

from rco.core import textio
from rco.core.modules import dir_of
from rco.lang.facts import RepoFacts, _norm
from rco.lang.graphql.extract import GRAPHQL_EXT

_IMPORT = re.compile(r'^[ \t]*#[ \t]*import[ \t]+["\']([^"\']+)["\']', re.M)
# graphql-codegen and graphql-config file names (YAML, JSON or a JS/TS module)
CODEGEN_NAMES = ("codegen.yml", "codegen.yaml", "codegen.json", "codegen.ts", "codegen.js", "codegen.cjs",
                 "codegen.mjs", ".graphqlrc", ".graphqlrc.yml", ".graphqlrc.yaml", ".graphqlrc.json",
                 ".graphqlrc.ts", ".graphqlrc.js", "graphql.config.yml", "graphql.config.yaml",
                 "graphql.config.json", "graphql.config.ts", "graphql.config.js")
_STRING = re.compile(r"""["']([^"'\n]+)["']|(?<![\w./*{}@-])([\w.][\w./*{}@,-]*\.(?:graphqls?|gql))\b""")
_KEY = re.compile(r"""(?:^|[\s{,])["']?([\w.@-][\w./@-]*)["']?[ \t]*:(?!//)""", re.M)
_OUT_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".d.ts", ".json", ".py", ".go", ".kt",
            ".java", ".swift", ".dart", ".cs", ".rb", ".php", ".rs")


def _graphql(path: str, text: str, f: RepoFacts) -> set[str]:
    hits: set[str] = set()
    for spec in _IMPORT.findall(text):
        p = _norm(posixpath.join(dir_of(path) if dir_of(path) != "." else "", spec))
        if p and p in f.paths:
            hits.add(p)
    return hits


def _expand(pattern: str) -> list[str]:
    """A glob with `{a,b}` alternatives as plain globs."""
    m = re.search(r"\{([^{}]*)\}", pattern)
    if not m:
        return [pattern]
    return [x for alt in m.group(1).split(",") for x in _expand(pattern[:m.start()] + alt + pattern[m.end():])]


def _glob(pattern: str) -> list[re.Pattern[str]]:
    """Regexes for a codegen glob: `**/` is any directories, `*` stays in one."""
    out = []
    for g in _expand(pattern):
        rx = re.escape(g).replace(r"\*\*/", "\0").replace(r"\*\*", "\1").replace(r"\*", "[^/]*")
        out.append(re.compile(rx.replace("\0", "(?:.*/)?").replace("\1", ".*")))
    return out


def generated(config: str, text: str, paths: frozenset[str]) -> dict[str, tuple[str, ...]]:
    """Output file -> the .graphql files a codegen config generates it from (best effort, text only)."""
    base = dir_of(config)
    base = "" if base == "." else base + "/"
    graphql = sorted(p for p in paths if p.endswith(GRAPHQL_EXT))
    inputs: set[str] = set()
    for a, b in _STRING.findall(text):
        s = (a or b).strip().removeprefix("./")
        if "://" in s or not any(x.endswith(GRAPHQL_EXT) for x in _expand(s)):
            continue
        neg = s.startswith("!")
        rxs = _glob(base + s.lstrip("!"))
        hit = {p for p in graphql if any(rx.fullmatch(p) for rx in rxs)}
        inputs = inputs - hit if neg else inputs | hit
    if not inputs:
        return {}
    outs: dict[str, tuple[str, ...]] = {}
    for key in _KEY.findall(text):
        k = key.removeprefix("./")
        if k.endswith("/") and k.strip("./"):
            under = base + k
            for p in paths:
                if p.startswith(under) and not p.endswith(GRAPHQL_EXT):
                    outs[p] = tuple(sorted(inputs))
        elif k.endswith(_OUT_EXT) and base + k in paths:
            outs[base + k] = tuple(sorted(inputs))
    return outs


def index(paths: frozenset[str], sources: Mapping[str, bytes]) -> dict[str, object]:
    """graphql-codegen output -> the .graphql files it is generated from, over every codegen config."""
    out: dict[str, set[str]] = {}
    for p in sorted(paths):
        if p.rsplit("/", 1)[-1] in CODEGEN_NAMES and p in sources:
            for o, ins in generated(p, textio.decode_outside(sources[p], strip_bom=True), paths).items():
                out.setdefault(o, set()).update(ins)
    generated_map = {o: set(v) for o, v in out.items()}
    # recall-biased stub linking: a committed *.generated.* client that no codegen
    # config names still links the GraphQL files, so a schema change reaches the
    # tests that import that client. prefer an extra selected test over a missed
    # contract test. A name that holds one schema stem links that schema; otherwise
    # every .graphql/.gql file is linked.
    graphql = sorted(p for p in paths if p.endswith(GRAPHQL_EXT))
    if graphql:
        stems = {}
        for g in graphql:
            stems.setdefault(g.rsplit("/", 1)[-1].split(".", 1)[0].lower(), []).append(g)
        for p in sorted(paths):
            name = p.rsplit("/", 1)[-1].lower()
            if p in generated_map or not any(name.endswith(s) for s in (
                    ".generated.ts", ".generated.tsx", ".generated.js", ".generated.jsx",
                    ".generated.d.ts", ".generated.py", ".generated.go")):
                continue
            stem = name.split(".", 1)[0]
            hit = stems.get(stem)
            generated_map[p] = set(hit if hit else graphql)
    return {"gql_generated": {o: tuple(sorted(v)) for o, v in sorted(generated_map.items())}}


def _graphql_externals(path: str, text: str, f: RepoFacts) -> set[str]:
    """#import specifiers that resolve to no in-repo GraphQL file."""
    out: set[str] = set()
    for spec in _IMPORT.findall(text):
        if spec.startswith((".", "/")):
            continue
        p = _norm(posixpath.join(dir_of(path) if dir_of(path) != "." else "", spec))
        if not p or p not in f.paths:
            out.add(spec)
    return out
