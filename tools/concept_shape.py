#!/usr/bin/env python3
"""Code-shape and structural feature extraction for concept classification (card 1483).

Standard library only; deterministic and offline; not imported by src/rco.
It reads language-aware import signals, Python AST code-shape signals
(bases, decorators, method patterns, control constructs), and structural
path roles to complement filename/token features in concept classifiers.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any

_GO_IMPORT_RE = re.compile(r'import\s+(?:"([^"]+)"|\(([^)]*)\))', re.S)
_GO_STR_RE = re.compile(r'"([^"]+)"')
_TS_IMPORT_RE = re.compile(
    r"""(?:import\s+[^'"]*?\s+from\s+|require\s*\(\s*)['"]([^'"]+)['"]"""
)
_PY_IMPORT_RE = re.compile(
    r"^\s*(?:from\s+([A-Za-z0-9_.]+)\s+import|import\s+([A-Za-z0-9_., \t]+))",
    re.M,
)

_ROUTE_DECS = ("route", "get", "post", "put", "delete", "patch", "head", "options", "api_view")
_CLI_DECS = ("command", "group", "option", "argument", "cli")
_VALIDATOR_DECS = ("validator", "field_validator", "model_validator", "validates", "pre_load", "post_load")
_CACHE_DECS = ("lru_cache", "cache", "cached_property", "cached")
_FIXTURE_DECS = ("fixture", "mark.parametrize")
_DATACLASS_DECS = ("dataclass", "attrs.define", "attr.s", "define", "frozen")

_PATH_ROLE_PARTS: dict[str, tuple[str, ...]] = {
    "tests": ("test", "tests", "__tests__", "spec", "specs"),
    "fixtures": ("fixture", "fixtures", "testdata", "conftest.py"),
    "benchmarks": ("bench", "benches", "benchmark", "benchmarks", "perf"),
    "migrations": ("migration", "migrations", "alembic"),
    "cli": ("cli", "cmd", "commands", "bin"),
    "api": ("api", "routes", "endpoints", "views", "handlers", "controllers"),
    "docs": ("doc", "docs", "documentation"),
    "build": ("setup.py", "pyproject.toml", "makefile", "dockerfile", "ci", "scripts"),
    "examples": ("example", "examples", "samples", "demo", "demos"),
}


def extract_imports(src: str, path: str) -> list[str]:
    """Return sorted unique module/package imports from Python, Go, or JS/TS source."""
    out: set[str] = set()
    low = path.lower()
    if low.endswith(".py"):
        try:
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name:
                            out.add(alias.name.split(".")[0].lower())
                            out.add(alias.name.lower())
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        out.add(node.module.split(".")[0].lower())
                        out.add(node.module.lower())
        except (SyntaxError, ValueError):
            for match in _PY_IMPORT_RE.finditer(src[:30000]):
                if match.group(1):
                    mod = match.group(1).lstrip(".")
                    if mod:
                        out.add(mod.split(".")[0].lower())
                        out.add(mod.lower())
                elif match.group(2):
                    for part in match.group(2).split(","):
                        mod = part.strip().split()[0] if part.strip() else ""
                        if mod:
                            out.add(mod.split(".")[0].lower())
                            out.add(mod.lower())
    elif low.endswith(".go"):
        for match in _GO_IMPORT_RE.finditer(src[:20000]):
            if match.group(1):
                pkg = match.group(1).lower()
                out.add(pkg)
                out.add(pkg.split("/")[-1])
            elif match.group(2):
                for pkg in _GO_STR_RE.findall(match.group(2)):
                    low_pkg = pkg.lower()
                    out.add(low_pkg)
                    out.add(low_pkg.split("/")[-1])
    elif low.endswith((".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")):
        for match in _TS_IMPORT_RE.finditer(src[:20000]):
            pkg = match.group(1).lower()
            if not pkg.startswith("."):
                out.add(pkg)
                out.add(pkg.split("/")[0])
    return sorted(out)


def _ast_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _ast_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Call):
        return _ast_name(node.func)
    if isinstance(node, ast.Subscript):
        return _ast_name(node.value)
    return ""


def _dec_matches(dec_low: str, names: tuple[str, ...]) -> bool:
    for name in names:
        if dec_low == name or dec_low.endswith("." + name):
            return True
    return False


def extract_ast_signals(src: str, path: str) -> dict[str, Any]:
    """Extract deterministic code-shape signals from a source file."""
    bases: set[str] = set()
    decorators: set[str] = set()
    classes: list[str] = []
    funcs: list[str] = []
    methods: list[str] = []
    flags: dict[str, bool] = {
        "has_async": False,
        "has_visit_methods": False,
        "has_exception_cls": False,
        "has_abc_or_protocol": False,
        "has_dataclass_or_vo": False,
        "has_nn_module": False,
        "has_route_dec": False,
        "has_fixture_dec": False,
        "has_cache_dec": False,
        "has_cli_dec": False,
        "has_validator_dec": False,
        "has_wraps": False,
        "has_test_funcs": False,
        "has_bench_funcs": False,
        "has_main_guard": False,
    }

    low = path.lower()
    if low.endswith(".py"):
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError):
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.AsyncFunctionDef):
                    flags["has_async"] = True
                if isinstance(node, ast.If):
                    test_src = ast.unparse(node.test) if hasattr(ast, "unparse") else ""
                    if "__name__" in test_src and "__main__" in test_src:
                        flags["has_main_guard"] = True
                if isinstance(node, ast.ClassDef):
                    classes.append(node.name)
                    for base in node.bases:
                        bname = _ast_name(base)
                        if bname:
                            bases.add(bname)
                            blow = bname.lower()
                            if blow.endswith(("error", "exception", "warning")):
                                flags["has_exception_cls"] = True
                            if blow in ("abc", "abc.abc", "protocol", "typing.protocol"):
                                flags["has_abc_or_protocol"] = True
                            if blow in ("namedtuple", "typing.namedtuple", "typeddict", "basemodel"):
                                flags["has_dataclass_or_vo"] = True
                            if blow in ("nn.module", "torch.nn.module", "module"):
                                flags["has_nn_module"] = True
                    for dec in node.decorator_list:
                        dname = _ast_name(dec)
                        if dname:
                            decorators.add(dname)
                            if _dec_matches(dname.lower(), _DATACLASS_DECS):
                                flags["has_dataclass_or_vo"] = True
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            methods.append(item.name)
                            if item.name.startswith("visit_"):
                                flags["has_visit_methods"] = True
                            if item.name.startswith("test_"):
                                flags["has_test_funcs"] = True
                            if item.name.startswith(("bench_", "benchmark_")):
                                flags["has_bench_funcs"] = True
                            for dec in item.decorator_list:
                                dname = _ast_name(dec)
                                if dname:
                                    decorators.add(dname)
                                    dlow = dname.lower()
                                    if _dec_matches(dlow, _ROUTE_DECS):
                                        flags["has_route_dec"] = True
                                    if _dec_matches(dlow, _FIXTURE_DECS):
                                        flags["has_fixture_dec"] = True
                                    if _dec_matches(dlow, _CACHE_DECS):
                                        flags["has_cache_dec"] = True
                                    if _dec_matches(dlow, _CLI_DECS):
                                        flags["has_cli_dec"] = True
                                    if _dec_matches(dlow, _VALIDATOR_DECS):
                                        flags["has_validator_dec"] = True
                                    if dlow == "wraps" or dlow.endswith(".wraps"):
                                        flags["has_wraps"] = True
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    funcs.append(node.name)
                    if node.name.startswith("test_"):
                        flags["has_test_funcs"] = True
                    if node.name.startswith(("bench_", "benchmark_")):
                        flags["has_bench_funcs"] = True
                    for dec in node.decorator_list:
                        dname = _ast_name(dec)
                        if dname:
                            decorators.add(dname)
                            dlow = dname.lower()
                            if _dec_matches(dlow, _ROUTE_DECS):
                                flags["has_route_dec"] = True
                            if _dec_matches(dlow, _FIXTURE_DECS):
                                flags["has_fixture_dec"] = True
                            if _dec_matches(dlow, _CACHE_DECS):
                                flags["has_cache_dec"] = True
                            if _dec_matches(dlow, _CLI_DECS):
                                flags["has_cli_dec"] = True
                            if _dec_matches(dlow, _VALIDATOR_DECS):
                                flags["has_validator_dec"] = True
                            if dlow == "wraps" or dlow.endswith(".wraps"):
                                flags["has_wraps"] = True
    elif low.endswith((".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")):
        if re.search(r"\basync\s+(?:function|\(|[A-Za-z_])", src):
            flags["has_async"] = True
        if re.search(r"\b(?:describe|it|test)\s*\(", src):
            flags["has_test_funcs"] = True
    elif low.endswith(".go"):
        if re.search(r"^func\s+Test[A-Z]", src, re.M):
            flags["has_test_funcs"] = True
        if re.search(r"^func\s+Benchmark[A-Z]", src, re.M):
            flags["has_bench_funcs"] = True

    return {
        "bases": sorted(bases),
        "decorators": sorted(decorators),
        "classes": classes,
        "funcs": funcs,
        "methods": methods,
        **flags,
    }


def extract_path_roles(path: str) -> list[str]:
    """Return sorted structural roles inferred from path segments."""
    parts = [p.lower() for p in PurePosixPath(path.replace("\\", "/")).parts]
    stem = PurePosixPath(path.replace("\\", "/")).name.lower()
    roles: set[str] = set()
    for role, markers in _PATH_ROLE_PARTS.items():
        if any(p in markers for p in parts) or stem in markers:
            roles.add(role)
    if stem.startswith("test_") or stem.endswith(("_test.py", "_test.go", ".test.ts", ".test.js", ".spec.ts", ".spec.js")):
        roles.add("tests")
    return sorted(roles)


def shape_tokens(src: str, path: str) -> list[str]:
    """Return deterministic prefixed code-shape tokens for a source file."""
    toks: set[str] = set()
    for imp in extract_imports(src, path):
        toks.add(f"imp:{imp}")
    for role in extract_path_roles(path):
        toks.add(f"role:{role}")
    sig = extract_ast_signals(src, path)
    for k, v in sig.items():
        if isinstance(v, bool) and v:
            toks.add(f"shape:{k}")
    for base in sig["bases"]:
        toks.add(f"base:{base.lower()}")
    for dec in sig["decorators"]:
        toks.add(f"dec:{dec.lower()}")
    return sorted(toks)


def extract_file_shape(src: str, path: str) -> dict[str, Any]:
    """Extract the full code-shape record for one file."""
    imports = extract_imports(src, path)
    roles = extract_path_roles(path)
    sig = extract_ast_signals(src, path)
    active_flags = sorted(k for k, v in sig.items() if isinstance(v, bool) and v)
    toks = shape_tokens(src, path)
    return {
        "path": path,
        "imports": imports,
        "roles": roles,
        "flags": active_flags,
        "bases": sig["bases"],
        "decorators": sig["decorators"],
        "n_classes": len(sig["classes"]),
        "n_funcs": len(sig["funcs"]),
        "n_methods": len(sig["methods"]),
        "tokens": toks,
    }


def format_shape_md(records: list[dict[str, Any]]) -> str:
    """Format code-shape records as compact Markdown for agent ingestion."""
    lines = [
        "| path | roles | flags | imports | tokens |",
        "|---|---|---|---|---:|",
    ]
    for rec in records:
        roles = ", ".join(rec["roles"]) or "-"
        flags = ", ".join(rec["flags"]) or "-"
        imps = ", ".join(rec["imports"][:6])
        if len(rec["imports"]) > 6:
            imps += f" (+{len(rec['imports']) - 6})"
        imps = imps or "-"
        lines.append(f"| {rec['path']} | {roles} | {flags} | {imps} | {len(rec['tokens'])} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="+", type=Path, help="source file(s) to inspect")
    ap.add_argument(
        "--format",
        choices=["md", "json"],
        default="md",
        help="output format (default: md for compact agent context; json for programmatic slicing)",
    )
    args = ap.parse_args(argv)
    records = []
    for p in args.paths:
        src = p.read_text(encoding="utf-8", errors="replace")
        records.append(extract_file_shape(src, p.as_posix()))
    if args.format == "json":
        print(json.dumps(records, indent=2, sort_keys=True))
    else:
        print(format_shape_md(records), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
