"""HTTP routes for Rails routes files and Sinatra apps (tree-contract section 6).

Read from one file, nothing compiled or run. `get "/users", to: "users#index"` (also post, put,
patch, delete, head, options, `match ... via:`, and `root "home#index"`) is a ROUTE named
`GET /users`. In a Rails routes file (`routes.draw` or a file named routes) a path needs no
leading slash, `namespace :admin do` and `scope "/api" do` blocks add their path, and `resources
:users` is the seven REST routes (`only:` and `except:` narrow them), with `member do` and
`collection do` blocks under it. Blocks are tracked by indentation. In any other Ruby file only
a `get "/path"` call with a leading slash counts (Sinatra).
"""
from __future__ import annotations

import re
from typing import ClassVar

from rco.core import textio
from rco.core.model import Node, SourceFile
from rco.lang.cmdtext import VERBS, join_path, route, unique
from rco.lang.engine import scan

_VERB = re.compile(r"^([ \t]*)(get|post|put|patch|delete|head|options|match|root)\b[ \t(]*(.*)$")
_BLOCK = re.compile(r"^([ \t]*)(namespace|scope|resources|resource|member|collection)\b[ \t(]*(.*?)\s*do\b")
_END = re.compile(r"^([ \t]*)end\b")
_RES = re.compile(r"^([ \t]*)(resources|resource)\b[ \t(]*(.*)$")
_STR = re.compile(r"""^:?(['"]?)([\w/:*.{}-]+)\1""")
_PATH_OPT = re.compile(r"\bpath\s*(?::|=>)\s*['\"]([^'\"]*)['\"]")
_ONLY = re.compile(r"\b(only|except)\s*(?::|=>)\s*(\[[^\]]*\]|%i\[[^\]]*\]|:\w+)")
_VIA = re.compile(r"\bvia\s*(?::|=>)\s*(\[[^\]]*\]|:\w+)")
_REST = (("index", "GET", ""), ("create", "POST", ""), ("new", "GET", "/new"), ("show", "GET", "/:id"),
         ("edit", "GET", "/:id/edit"), ("update", "PATCH", "/:id"), ("update", "PUT", "/:id"),
         ("destroy", "DELETE", "/:id"))
_ONE = (("create", "POST", ""), ("new", "GET", "/new"), ("show", "GET", ""), ("edit", "GET", "/edit"),
        ("update", "PATCH", ""), ("update", "PUT", ""), ("destroy", "DELETE", ""))


def _resource_routes(table, pre: str, name: str, rest: str) -> list[Node]:
    """The routes of a resources (or resource) line, narrowed by only: or except:."""
    m = _ONLY.search(rest)
    acts = set(re.findall(r"\w+", m.group(2))) if m else set()
    return [route(verb, join_path(pre, name, tail)) for act, verb, tail in table
            if not m or (act in acts) == (m.group(1) == "only")]


def _routes(lines: list[str], rails: bool) -> list[Node]:
    out: list[Node] = []
    stack: list[tuple[int, str, str, str]] = []  # (indent, prefix, kind, resource path)
    for line in lines:
        if not line.strip():
            continue
        em = _END.match(line)
        if em and stack and len(em.group(1)) <= stack[-1][0]:
            stack.pop()
            continue
        pre = join_path(*[p for _, p, _, _ in stack]) if stack else ""
        bm = _BLOCK.match(line) if rails else None
        rm = _RES.match(line) if rails else None
        if bm:
            ind, kw, rest = len(bm.group(1)), bm.group(2), bm.group(3)
            sm = _STR.match(rest.strip())
            name = sm.group(2) if sm else ""
            if kw == "namespace":
                stack.append((ind, "/" + name, kw, ""))
            elif kw == "scope":
                pm = _PATH_OPT.search(rest)
                stack.append((ind, (pm.group(1) if pm else (name if "/" in name or sm and sm.group(1) else "")), kw, ""))
            elif kw in ("resources", "resource"):
                table = _REST if kw == "resources" else _ONE
                out += _resource_routes(table, pre, name, rest)
                base = join_path(pre, name)
                stack.append((ind, f"/{name}/:{re.sub(r's$', '', name)}_id" if kw == "resources" else f"/{name}", kw, base))
            else:  # member or collection, under the nearest resource
                res = next((r for _, _, k, r in reversed(stack) if r), "")
                one = res + ("/:id" if kw == "member" else "")
                stack.append((ind, "", kw, one))
            continue
        if rm and not line.rstrip().endswith("do"):
            out += _resource_routes(_REST if rm.group(2) == "resources" else _ONE, pre,
                                    (_STR.match(rm.group(3).strip()) or [None, "", ""])[2], rm.group(3))
            continue
        vm = _VERB.match(line)
        if not vm:
            continue
        verb, rest = vm.group(2), vm.group(3).strip()
        if verb == "root":
            if rails:
                out.append(route("GET", join_path(pre)))
            continue
        sm = _STR.match(rest)
        if not sm:
            continue
        path = sm.group(2)
        if not rails and not (sm.group(1) and path.startswith(("/", "*"))):
            continue  # Sinatra: a quoted path with a leading slash
        base = next((r for _, _, k, r in reversed(stack) if k in ("member", "collection")), "")
        full = join_path(base, path) if base and not path.startswith("/") else join_path(pre, path)
        if verb == "match":
            vi = _VIA.search(rest)
            verbs = [v.upper() for v in re.findall(r"\w+", vi.group(1))] if vi else ["ANY"]
            verbs = [VERBS.get(v.lower(), v) if v != "ALL" else "ANY" for v in verbs]
        else:
            verbs = [VERBS[verb]]
        out += [route(v, full) for v in verbs]
    return out


def _extract(src: SourceFile) -> list[Node]:
    data = src.data
    if not any(k in data for k in (b"get", b"post", b"root", b"match", b"resource")):
        return []
    try:
        text = textio.decode_outside(data)
        rails = "routes.draw" in text or src.path.rsplit("/", 1)[-1].startswith("routes")
        s = scan(text, "ruby")
        return [Node(n.kind, n.name, src.path) for n in unique(_routes(s.nc.split("\n"), rails))]
    except Exception:  # noqa: BLE001 - extractors never raise (contract rule 2)
        return []


class RubyHttpExtractor:
    name: ClassVar[str] = "rubyhttp"
    version: ClassVar[str] = "1"

    def claims(self, path: str) -> bool:
        return path.endswith(".rb") and "/spec/" not in "/" + path and not path.endswith("_spec.rb")

    def extract(self, src: SourceFile) -> list[Node]:
        return _extract(src) if self.claims(src.path) else []
