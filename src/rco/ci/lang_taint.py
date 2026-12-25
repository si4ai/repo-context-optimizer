"""transitive symbol taint and function-level test narrowing for non-Python languages.

Shared by `rco tests` (rco.ci.nodes.select) and `rco touch` (rco.ci.touch.selection) so
JS/TS, Go, Rust, Java, C#, Kotlin, PHP, Ruby, Swift, and C/C++ all propagate changed
symbols through intermediate callers and narrow test files to exact test functions.

Precision-vs-recall tradeoff:
- Recall-biased when uncertain: parse failures, files with zero recognized test functions,
  changes outside any function (constants, types, structs, module-level code), fixture
  hook changes, `--cautious` mode, and changes matched by zero test functions across the
  language all fall back to running the affected test file whole.
- Precision gain on file-level import fan-out: when at least one test function in the
  language matches the transitively tainted set (proving the change is covered by narrowed
  tests), an affected test file that parsed cleanly, defines recognized test functions,
  has no outside-function/hook change, and has zero test functions touching any tainted
  symbol is dropped (matching Python's `pick_from_facts` behavior).
"""
from __future__ import annotations

from typing import Mapping, Sequence

from rco.ci import fn_nodes, go_nodes, js_nodes, rust_nodes
from rco.registry import is_dotted, lang_of, pick

WHOLE = fn_nodes.WHOLE
_UNNAMED_WHY = "no test function names a change"
_ROUNDS = 12

_LANG_TESTS = (
    (go_nodes.is_go_test, go_nodes.pick_go_tests),
    (js_nodes.is_js_test, js_nodes.pick_js_tests),
    (rust_nodes.is_rust_test, rust_nodes.pick_rust_tests),
    (fn_nodes.is_fn_test, fn_nodes.pick_fn_tests),
)

_GO = lang_of("main.go")
_JS = lang_of("main.js")
_RUST = lang_of("lib.rs")


def _file_helpers(path: str, data: bytes) -> list[tuple[str, set[str]]]:
    """(function_or_method_name, identifiers_used_in_body) for one non-Python file."""
    lang = lang_of(path)
    if lang == _JS:
        return [(n, js_nodes.uses(body)) for n, body in js_nodes._funcs(data, path).items()]
    if lang == _GO:
        return [(n, go_nodes.uses(body)) for n, body in go_nodes._funcs(data).items()
                if not go_nodes.is_test_func(n)]
    if lang == _RUST:
        return [(n, rust_nodes.uses(body)) for n, body in rust_nodes._funcs(data).items()]
    spec = pick(lang) if lang else None
    if spec is not None and spec.script_text is not None:  # a component: its script's functions
        from rco.core import textio
        part = spec.script_text(path, textio.decode_outside(data))
        return [(n, js_nodes.uses(body)) for n, body in js_nodes._funcs(textio.encode_outside(part), "a.js").items()]
    if fn_nodes.is_fn_file(path):
        idx = fn_nodes._index(path, data)
        if idx is not None:
            return [(n, set(used)) for n, used in idx.helpers]
    return []


def spread_lang_taint(seed_names: set[str], files: Sequence[str],
                      head_src: Mapping[str, bytes]) -> set[str]:
    """transitively propagate non-Python symbol names through callers in `files`."""
    names = set(seed_names)
    if not names:
        return names
    # collect helper (name, used) pairs once across affected non-Python files
    indexed: list[list[tuple[str, set[str]]]] = []
    for p in files:
        if is_dotted(p) or p not in head_src:
            continue
        # a file whose functions are not parsed has no helpers: do not read its blob
        if not _may_have_helpers(p):
            continue
        helpers = _file_helpers(p, head_src[p])
        if helpers:
            indexed.append(helpers)
    for _ in range(_ROUNDS):
        before = len(names)
        for helpers in indexed:
            for fn_name, used in helpers:
                if fn_name not in names and (used & names):
                    names.add(fn_name)
        if len(names) == before:
            break
    return names


def _may_have_helpers(path: str) -> bool:
    """True when _file_helpers can return helpers for path, without reading it."""
    if _is_parsed_non_py(path):
        return True
    lang = lang_of(path)
    spec = pick(lang) if lang else None
    return spec is not None and getattr(spec, "script_text", None) is not None


def _is_parsed_non_py(path: str) -> bool:
    lang = lang_of(path)
    return lang in (_JS, _GO, _RUST) or fn_nodes.is_fn_file(path)


def select_non_python_tests(
    tests: Sequence[str],
    files: Sequence[str],
    head_src: Mapping[str, bytes],
    lang_names: set[str],
    lang_own: Mapping[str, set[str]],
    why: dict[str, str],
    cautious: bool = False,
    rust_inline_files: Sequence[str] = (),
) -> tuple[list[str], list[tuple[str, str]]]:
    """Narrow non-Python test files to `path::test_name` nodes with transitive taint."""
    tainted = spread_lang_taint(lang_names, files, head_src)
    tests_set = set(tests)
    has_opaque = any(
        not is_dotted(p) and p not in tests_set and not _is_parsed_non_py(p)
        for p in files
    )
    out: list[str] = []
    whole: list[tuple[str, str]] = []
    picked_langs: set[str] = set()
    deferred_zero: list[tuple[str, str, str]] = []  # (path, lang, fallback_reason)

    for t in tests:
        if is_dotted(t):
            continue
        picker = next((pick for pred, pick in _LANG_TESTS if pred(t)), None)
        if picker is None or t not in head_src:
            out.append(t)
            whole.append((t, "not a Python test file"))
            continue
        own = lang_own.get(t, set())
        # also propagate through helper functions defined inside the test file itself
        local_tainted = spread_lang_taint(tainted | own, (t,), head_src)
        picked, greason = picker(t, head_src[t], local_tainted, why, own)
        if greason is None and picked:
            out += picked
            picked_langs.add(lang_of(t) or "")
        elif greason is None:
            deferred_zero.append((t, lang_of(t) or "", _UNNAMED_WHY))
        else:
            out.append(t)
            whole.append((t, greason))

    # Rust inline unit tests live in source files (#[test] / #[cfg(test)])
    for p in rust_inline_files:
        if rust_nodes.is_rust_file(p) and p in head_src and not rust_nodes.is_rust_test(p):
            own = lang_own.get(p, set())
            local_tainted = spread_lang_taint(tainted | own, (p,), head_src)
            picked, greason = rust_nodes.pick_rust_tests(p, head_src[p], local_tainted, why, own)
            if greason is None and picked:
                out += picked
                picked_langs.add(_RUST)

    for t, lang, reason in deferred_zero:
        if not cautious and not has_opaque and lang in picked_langs:
            continue
        out.append(t)
        whole.append((t, reason))

    return out, whole
