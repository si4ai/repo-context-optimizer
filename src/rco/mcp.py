"""`rco mcp`: a thin stdio MCP server for agents that call tools (card 1610).

It speaks MCP over stdin/stdout as newline-delimited JSON-RPC 2.0 (one message
per line), with the standard library only. Five tools wrap the CLI commands
an agent uses while it works:

- `rco_map_for` runs `rco map --for FILE...`
- `rco_touch` runs `rco touch SYMBOL...`
- `rco_tests` runs `rco tests [BASE [HEAD]]`
- `rco_suspects` runs `rco suspects`
- `rco_doc_sync` runs `rco map --doc-sync`

Each tool runs the command in this process and returns exactly what the
command printed, so a tool and its command never drift apart. The tools an
agent reads whole (`rco_map_for`, `rco_touch`, `rco_doc_sync`) return compact Markdown by
default; `rco_tests` and `rco_suspects` keep their JSON default. Every tool
takes `format` (`markdown` or `json`) to override.

`rco init --agents` writes the client config (`.mcp.json`) that points an
agent at `rco mcp`.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
from typing import Any, BinaryIO

from rco import __version__
from rco.core import textio

PROTOCOL = "2025-06-18"
FORMATS = ("markdown", "json")

_REPO = {"type": "string", "description": "git repository (default: the server's working directory)"}
_FORMAT = {"type": "string", "enum": list(FORMATS),
           "description": "output format; overrides the tool's default"}


def _schema(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": {**props, "repo": _REPO, "format": _FORMAT},
            "required": required or []}


# tool name -> (description, input schema, default format or None for the CLI default)
TOOLS: dict[str, tuple[str, dict[str, Any], str | None]] = {
    "rco_map_for": (
        "Outline the files named and the files they import (rco map --for), so an agent can "
        "look code up before reading it. Compact Markdown by default.",
        _schema({"files": {"type": "array", "items": {"type": "string"},
                           "description": "paths to look up, relative to the repo top"}},
                ["files"]),
        "markdown"),
    "rco_touch": (
        "Lists callers, touched files and selected tests for a planned list of symbols, before any "
        "diff exists (rco touch). Compact Markdown by default.",
        _schema({"symbols": {"type": "array", "items": {"type": "string"},
                             "description": "planned symbol names: fn, Class.method, "
                                            "path/to/file:name or module:name"},
                 "sha": {"type": "string", "description": "commit to inspect (default: HEAD)"}}),
        "markdown"),
    "rco_tests": (
        "The tests that can see a change (rco tests). JSON by default.",
        _schema({"base": {"type": "string", "description": "base commit"},
                 "head": {"type": "string", "description": "head commit (default: HEAD)"},
                 "worktree": {"type": "boolean",
                              "description": "compare BASE (default HEAD) with the working tree"},
                 "staged": {"type": "boolean",
                            "description": "compare BASE (default HEAD) with the index"}}),
        "json"),
    "rco_suspects": (
        "Lines worth a second look: hidden code, backdoors, weakened checks; candidates, not "
        "a verdict (rco suspects). JSON by default.",
        _schema({"rev": {"type": "string", "description": "commit to read (default: HEAD)"},
                 "diff": {"type": "boolean", "description": "read only what a change adds"},
                 "base": {"type": "string", "description": "with diff: base commit"},
                 "head": {"type": "string", "description": "with diff: head commit"},
                 "worktree": {"type": "boolean", "description": "read the working tree"},
                 "min_confidence": {"type": "string", "enum": ["low", "medium", "high"]}}),
        "json"),
    "rco_doc_sync": (
        "Two-way docs <-> code consistency across trees and forest (rco map --doc-sync). "
        "Also supports diff-scoped PR checks, strict exit code 1 on drift, and ignore globs. "
        "Compact Markdown by default.",
        _schema({"diff": {"type": ["boolean", "string"],
                          "description": "scope to drift introduced or touched since BASE "
                                         "(true for default merge-base/HEAD~1, or a BASE ref string)"},
                 "strict": {"type": "boolean",
                            "description": "exit 1 when actionable drift findings are reported"},
                 "ignore": {"type": "array", "items": {"type": "string"},
                            "description": "globs to skip doc or code paths (added to [docs] ignore)"},
                 "sha": {"type": "string", "description": "commit to inspect (default: HEAD)"}}),
        "markdown"),
}


class ToolError(ValueError):
    """Bad tool arguments; reported as a tool result with isError."""


def _strings(args: dict[str, Any], key: str) -> list[str]:
    val = args.get(key, [])
    if isinstance(val, str):
        val = [val]
    if not isinstance(val, list) or not all(isinstance(v, str) for v in val):
        raise ToolError(f"{key} must be a list of strings")
    return list(val)


def _opt(args: dict[str, Any], key: str) -> str | None:
    val = args.get(key)
    if val is not None and not isinstance(val, str):
        raise ToolError(f"{key} must be a string")
    return val


def argv_for(tool: str, args: dict[str, Any]) -> list[str]:
    """The CLI arguments one tool call runs."""
    argv: list[str]
    if tool == "rco_map_for":
        files = _strings(args, "files")
        if not files:
            raise ToolError("files must name at least one path")
        argv = ["map", "--for", *files]
    elif tool == "rco_touch":
        syms = _strings(args, "symbols")
        sha = _opt(args, "sha")
        argv = ["touch", *(["--sha", sha] if sha else []), *syms]
        if not syms:
            raise ToolError("symbols must name at least one symbol")
    elif tool == "rco_tests":
        argv = ["tests"]
        if args.get("worktree"):
            argv.append("--worktree")
        elif args.get("staged"):
            argv.append("--staged")
        argv += [r for r in (_opt(args, "base"), _opt(args, "head")) if r]
    elif tool == "rco_suspects":
        argv = ["suspects"]
        if args.get("diff"):
            argv.append("--diff")
        if args.get("worktree"):
            argv.append("--worktree")
        mc = _opt(args, "min_confidence")
        if mc:
            argv += ["--min-confidence", mc]
        revs = [_opt(args, "rev")] if not args.get("diff") else [_opt(args, "base"),
                                                                 _opt(args, "head")]
        argv += [r for r in revs if r]
    elif tool == "rco_doc_sync":
        argv = ["map", "--doc-sync"]
        sha = _opt(args, "sha")
        if sha:
            argv += ["--sha", sha]
        diff = args.get("diff")
        if diff is True:
            argv.append("--diff")
        elif isinstance(diff, str) and diff:
            argv += ["--diff", diff]
        elif diff not in (None, False, ""):
            raise ToolError("diff must be a boolean or base ref string")
        if args.get("strict"):
            argv.append("--strict")
        for g in _strings(args, "ignore"):
            argv += ["--ignore", g]
    else:
        raise ToolError(f"unknown tool {tool}")
    repo = _opt(args, "repo")
    if repo:
        argv += ["--repo", repo]
    fmt = _opt(args, "format") or TOOLS[tool][2]
    if fmt:
        if fmt not in FORMATS:
            raise ToolError("format must be markdown or json")
        argv += ["--format", fmt]
    return argv


class _Sink(io.TextIOBase):
    """A text stream whose .buffer collects bytes, as sys.stdout.buffer does."""

    def __init__(self) -> None:
        self.buffer = io.BytesIO()


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    """Run `rco ARGV` in this process; return (exit code, stdout, stderr)."""
    from rco import cli
    out, err = _Sink(), _Sink()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):  # type: ignore[type-var]
        code = cli.main(argv)
    return code, textio.decode_outside(out.buffer.getvalue()), \
        textio.decode_outside(err.buffer.getvalue())


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name not in TOOLS:
        raise ToolError(f"unknown tool {name}")
    code, out, err = run_cli(argv_for(name, args))
    text = out if code in (0, 1) or out else ""
    if err.strip():
        text = f"{text}{'' if text.endswith(chr(10)) or not text else chr(10)}{err}"
    if code not in (0, 1) and not text:
        text = f"rco exited {code}"
    return {"content": [{"type": "text", "text": text}], "isError": code not in (0, 1)}


def _result(mid: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def handle(msg: Any) -> dict[str, Any] | None:
    """The response to one JSON-RPC message, or None for a notification."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _error(None, -32600, "invalid request")
    method = msg.get("method")
    if "id" not in msg:
        return None  # a notification (notifications/initialized, ...)
    mid = msg["id"]
    params = msg.get("params") or {}
    if method == "initialize":
        want = params.get("protocolVersion") if isinstance(params, dict) else None
        return _result(mid, {"protocolVersion": want if isinstance(want, str) else PROTOCOL,
                             "capabilities": {"tools": {}},
                             "serverInfo": {"name": "rco", "version": __version__}})
    if method == "ping":
        return _result(mid, {})
    if method == "tools/list":
        return _result(mid, {"tools": [
            {"name": n, "description": d, "inputSchema": s} for n, (d, s, _) in TOOLS.items()]})
    if method == "tools/call":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return _error(mid, -32602, "tools/call needs params.name")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return _error(mid, -32602, "arguments must be an object")
        try:
            return _result(mid, call_tool(params["name"], args))
        except ToolError as e:
            return _result(mid, {"content": [{"type": "text", "text": str(e)}], "isError": True})
    return _error(mid, -32601, f"method not found: {method}")


def serve(stdin: BinaryIO | None = None, stdout: BinaryIO | None = None) -> int:
    """Read one JSON-RPC message per line until stdin ends; write one response per line."""
    inp = stdin if stdin is not None else sys.stdin.buffer
    outp = stdout if stdout is not None else sys.stdout.buffer
    try:
        for raw in inp:
            if not raw.strip():
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                resp: dict[str, Any] | None = _error(None, -32700, "parse error")
            else:
                resp = handle(msg)
            if resp is not None:
                outp.write(textio.json_bytes(resp, ensure_ascii=True) + b"\n")
                outp.flush()
    except OSError:
        return 0  # stdin is not readable (closed, or captured by a test runner): nothing to serve
    return 0
