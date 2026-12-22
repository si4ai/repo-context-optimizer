"""tools/concept_shape.py: deterministic stdlib code-shape feature extraction (card 1483)."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import concept_shape as cs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def test_python_imports_and_ast_signals():
    src = """
from dataclasses import dataclass
from functools import wraps
import click

@dataclass
class Token:
    raw: str

class CustomError(Exception):
    pass

class TreeWalker:
    def visit_node(self, node):
        return node

@click.command()
async def run_cli():
    return None

if __name__ == "__main__":
    run_cli()
"""
    imps = cs.extract_imports(src, "pkg/cli/runner.py")
    assert "dataclasses" in imps
    assert "functools" in imps
    assert "click" in imps

    sig = cs.extract_ast_signals(src, "pkg/cli/runner.py")
    assert sig["has_dataclass_or_vo"] is True
    assert sig["has_exception_cls"] is True
    assert sig["has_visit_methods"] is True
    assert sig["has_cli_dec"] is True
    assert sig["has_async"] is True
    assert sig["has_main_guard"] is True

    toks = cs.shape_tokens(src, "pkg/cli/runner.py")
    assert "imp:click" in toks
    assert "role:cli" in toks
    assert "shape:has_visit_methods" in toks
    assert "shape:has_cli_dec" in toks
    assert toks == sorted(toks)


def test_python_syntax_error_falls_back_to_regex_imports():
    bad_src = "import os\nfrom http.client import HTTPConnection\ndef broken(:\n"
    imps = cs.extract_imports(bad_src, "pkg/net.py")
    assert "os" in imps
    assert "http" in imps
    assert "http.client" in imps


def test_go_and_ts_imports_and_roles():
    go_src = '''package server
import (
    "net/http"
    "testing"
)
func TestHandler(t *testing.T) {}
func BenchmarkHandler(b *testing.B) {}
'''
    assert "net/http" in cs.extract_imports(go_src, "api/server_test.go")
    assert "http" in cs.extract_imports(go_src, "api/server_test.go")
    go_sig = cs.extract_ast_signals(go_src, "api/server_test.go")
    assert go_sig["has_test_funcs"] is True
    assert go_sig["has_bench_funcs"] is True
    assert "tests" in cs.extract_path_roles("api/server_test.go")
    assert "api" in cs.extract_path_roles("api/server_test.go")

    ts_src = '''import express from "express";
const local = require("./helper");
async function handle() { return null; }
'''
    ts_imps = cs.extract_imports(ts_src, "src/routes/users.ts")
    assert "express" in ts_imps
    assert "./helper" not in ts_imps
    assert cs.extract_ast_signals(ts_src, "src/routes/users.ts")["has_async"] is True


def test_cli_defaults_to_markdown_and_supports_json(tmp_path):
    sample = tmp_path / "app_cli.py"
    sample.write_text("import argparse\ndef main():\n    return 0\n", encoding="utf-8")

    md = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "concept_shape.py"), str(sample)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert md.returncode == 0, md.stderr
    assert "| path | roles | flags | imports | tokens |" in md.stdout
    assert "argparse" in md.stdout

    js = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "concept_shape.py"), "--format", "json", str(sample)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert js.returncode == 0, js.stderr
    data = json.loads(js.stdout)
    assert len(data) == 1
    assert "argparse" in data[0]["imports"]


def test_concept_shape_is_not_imported_by_runtime_package():
    hits = []
    for path in SRC.rglob("*.py"):
        if "concept_shape" in path.read_text(encoding="utf-8"):
            hits.append(str(path.relative_to(ROOT)))
    assert hits == []
