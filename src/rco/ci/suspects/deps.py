"""Dependency manifest, workflow action, and Dockerfile suspect checks."""
from __future__ import annotations

import re

from rco.ci import suspect_rules as R
from rco.ci.suspects.report import Hit, _snippet



def _one_edit(a: str, b: str) -> bool:
    """True when a and b differ by one insert, delete, replace or swap of neighbours."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        return len(d) == 1 or (len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]])
    s, t = (a, b) if len(a) < len(b) else (b, a)
    return any(t[:i] + t[i + 1:] == s for i in range(len(t)))


def _squat(name: str) -> str | None:
    n = name.lower().replace("_", "-")
    if n in R.POPULAR or len(n) < 5:
        return None
    return next((p for p in sorted(R.POPULAR) if _one_edit(n, p)), None)


def _dep(i: int, name: str, line: str, why: str | None, conf: str = "low") -> list[Hit]:
    out = []
    near = _squat(name)
    if near:
        out.append(Hit(i, "typosquat-name", 9, "medium",
                       f"the name {name} is one edit from the popular package {near}", _snippet(line, False)))
    if why:
        out.append(Hit(i, "dep-source" if conf == "medium" else "dep-unpinned", 9, conf, why,
                       _snippet(line, False)))
    return out


_INTERPRETER_KEY = re.compile(r"python")  # a Poetry table lists the interpreter next to the packages
_URL_DEP = re.compile(r"(?:git\+|https?://|git://|ssh://|github:|gitlab:|file:|\bgit\s*=)")
_REQ = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?\s*(.*)$")
_NPM_DEP = re.compile(r"^\s*\"([^\"]+)\"\s*:\s*\"([^\"]*)\"")
_TOML_ENTRY = re.compile(
    r"^\s*[\"']([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*((?:[<>=!~][^\"';]*|@[^\"']*)?(?:;[^\"']*)?)[\"']\s*,?\s*$")
_ACTION = re.compile(r"^\s*-?\s*uses:\s*(?P<ref>[^\s#]+)")
_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_FROM = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(?P<img>\S+)(?:\s+AS\s+(?P<as>\S+))?", re.I)


def dep_hits(path: str, lines: list[str]) -> list[Hit]:
    base = path.rsplit("/", 1)[-1]
    out: list[Hit] = []
    if R.DEP_FILES.search(path):
        if re.match(r"(?:requirements|constraints)", base):
            out += _req_hits(lines)
        elif base == "package.json":
            out += _npm_hits(lines)
        elif base == "pyproject.toml":
            out += _toml_hits(lines)
        elif base == "Gemfile":
            out += _gem_hits(lines)
        elif base == "Cargo.toml":
            out += _cargo_hits(lines)
        elif base == "go.mod":
            out += [Hit(i, "dep-source", 9, "medium", "a replace directive swaps a module for another source",
                        _snippet(ln, False)) for i, ln in enumerate(lines, 1)
                    if re.match(r"\s*replace\s", ln) and "=>" in ln]
    if R.WORKFLOW.search(path) or base in ("action.yml", "action.yaml"):
        out += _action_hits(lines)
    if base == "Dockerfile" or base.startswith("Dockerfile."):
        out += _from_hits(lines)
    return out


def _req_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    for i, raw in enumerate(lines, 1):
        ln = re.sub(r"\s+#.*$", "", raw).strip()
        if not ln or ln.startswith("#") or ln.startswith("-e ") or ln.startswith("-r ") or ln.startswith("-c "):
            continue
        if re.match(r"--(?:extra-)?index-url|--trusted-host|--find-links", ln):
            out.append(Hit(i, "dep-source", 9, "medium", "an extra package index or host is set (dependency confusion)",
                           _snippet(ln, False)))
            continue
        if ln.startswith("-"):
            continue
        m = _REQ.match(ln)
        if not m:
            continue
        name, spec = m.group(1), m.group(3)
        if _URL_DEP.search(ln):
            out += _dep(i, name, ln, "a dependency from a URL or a repository, not the package index", "medium")
        elif "==" not in spec and "--hash" not in ln:
            out += _dep(i, name, ln, "a dependency that is not pinned to one version", "low")
        else:
            out += _dep(i, name, ln, None)
    return out


def _npm_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    inside = False
    for i, ln in enumerate(lines, 1):
        if re.search(r"\"(?:dependencies|devDependencies|optionalDependencies|peerDependencies)\"\s*:\s*\{", ln):
            inside = True
            continue
        if inside and "}" in ln:
            inside = False
            continue
        m = _NPM_DEP.match(ln) if inside else None
        if not m:
            continue
        name, ver = m.groups()
        if ver in ("", "*", "latest", "x") or _URL_DEP.search(ver) or re.match(r"[\w.-]+/[\w.-]+(?:#.*)?$", ver):
            out += _dep(i, name, ln.strip(), "a dependency of any version, or from a URL or repository", "medium")
        elif ver[:1] in "^~<>":
            out += _dep(i, name, ln.strip(), "a dependency given as a range, not one version", "low")
        else:
            out += _dep(i, name.lstrip("@"), ln.strip(), None)
    return out


def _toml_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    inside = table = False
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if s.startswith("["):
            table = bool(re.search(r"(?:poetry|flit)[\w.-]*dependencies\]\s*$", s))
            inside = False
            continue
        if re.match(r"(?:[\w.-]+\s*=\s*\[|(?:dependencies|requires)\s*=\s*\[)", s) and not s.endswith("]"):
            inside = True
            continue
        if inside and s.startswith("]"):
            inside = False
            continue
        m = _TOML_ENTRY.match(ln) if inside else None
        if m:
            name, spec = m.groups()
            if _URL_DEP.search(spec) or "@" in spec:
                out += _dep(i, name, s, "a dependency from a URL or a repository, not the package index", "medium")
            elif "==" not in spec:
                out += _dep(i, name, s, "a dependency that is not pinned to one version", "low")
            else:
                out += _dep(i, name, s, None)
        elif table and (t := re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*=\s*(.*)$", ln)) and not _INTERPRETER_KEY.fullmatch(t.group(1)):
            name, val = t.groups()
            if _URL_DEP.search(val):
                out += _dep(i, name, s, "a dependency from a URL or a repository, not the package index", "medium")
            elif re.match(r"\"[\^~*>]", val):
                out += _dep(i, name, s, "a dependency given as a range, not one version", "low")
            else:
                out += _dep(i, name, s, None)
    return out


def _gem_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    for i, ln in enumerate(lines, 1):
        m = re.match(r"\s*gem\s+['\"]([^'\"]+)['\"](.*)$", ln)
        if not m:
            continue
        name, rest = m.groups()
        if re.search(r"\b(?:git|github|path|source):|:git\s*=>|:github\s*=>", rest):
            out += _dep(i, name, ln.strip(), "a gem from a repository or path, not the package index", "medium")
        elif not re.search(r"['\"][~<>=!\d]", rest):
            out += _dep(i, name, ln.strip(), "a gem with no version", "low")
        else:
            out += _dep(i, name, ln.strip(), None)
    return out


def _cargo_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    inside = False
    for i, ln in enumerate(lines, 1):
        if ln.strip().startswith("["):
            inside = bool(re.search(r"dependencies\]\s*$", ln.strip()))
            continue
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9_-]*)\s*=\s*(.*)$", ln) if inside else None
        if not m:
            continue
        name, val = m.groups()
        if _URL_DEP.search(val) or re.search(r"\bpath\s*=", val):
            out += _dep(i, name, ln.strip(), "a crate from a repository or path, not the registry", "medium")
        elif re.match(r"\"\*\"", val):
            out += _dep(i, name, ln.strip(), "a crate of any version", "medium")
        else:
            out += _dep(i, name, ln.strip(), None)
    return out


def _action_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    for i, ln in enumerate(lines, 1):
        m = _ACTION.match(ln)
        if not m:
            continue
        ref = m.group("ref").strip("\"'")
        if ref.startswith("./"):
            continue
        name, _, pin = ref.partition("@")
        if ref.startswith("docker://"):
            if "@sha256:" not in ref:
                out.append(Hit(i, "action-unpinned", 9, "low", "a container action not pinned by digest", _snippet(ln, False)))
        elif _SHA40.match(pin):
            continue
        elif pin in ("main", "master", "HEAD", "develop", "dev", "latest", "trunk", ""):
            out.append(Hit(i, "action-branch", 9, "medium", "an action pinned to a branch, which can change under you",
                           _snippet(ln, False)))
        else:
            out.append(Hit(i, "action-tag", 9, "low", "an action pinned by tag, not by commit sha", _snippet(ln, False)))
    return out


def _from_hits(lines: list[str]) -> list[Hit]:
    out: list[Hit] = []
    stages: set[str] = set()
    for i, ln in enumerate(lines, 1):
        m = _FROM.match(ln)
        if not m:
            continue
        img = m.group("img")
        if m.group("as"):
            stages.add(m.group("as"))
        if img == "scratch" or img in stages or "$" in img or "@sha256:" in img:
            continue
        out.append(Hit(i, "image-unpinned", 9, "low", "a base image not pinned by digest", _snippet(ln, False)))
    return out

