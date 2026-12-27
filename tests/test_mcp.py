"""`rco mcp`: the stdio MCP server (card 1610)."""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from rco import mcp
from rco.core import fixture


def _repo(tmp_path: Path) -> Path:
    repo, _ = fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "",
        "pkg/a.py": "def helper():\n    return 1\n\n\ndef f():\n    return helper()\n",
        "tests/test_a.py": "from pkg.a import f\n\n\ndef test_f():\n    assert f() == 1\n",
    })
    return repo


def _serve(msgs: list[object]) -> list[dict]:
    data = "".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in msgs)
    out = io.BytesIO()
    assert mcp.serve(io.BytesIO(data.encode()), out) == 0
    return [json.loads(line) for line in out.getvalue().decode().splitlines()]


def _steady(text: str) -> str:
    """Drop the wall time each measured stderr line ends with."""
    return re.sub(r" in \d+\.\d+s", "", text)


def _cli(repo: Path, *argv: str) -> str:
    # the tree under test supplies rco: its src goes first on PYTHONPATH
    src = str(Path(__file__).resolve().parents[1] / "src")
    prev = os.environ.get("PYTHONPATH")
    env = {**os.environ, "PYTHONPATH": src + (os.pathsep + prev if prev else "")}
    p = subprocess.run([sys.executable, "-m", "rco", *argv, "--repo", str(repo)],
                       capture_output=True, text=True, env=env)
    return _steady(p.stdout + p.stderr)


def _call(mid: int, name: str, args: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}}


def test_initialize_and_notification():
    got = _serve([{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": "2025-03-26"}},
                  {"jsonrpc": "2.0", "method": "notifications/initialized"},
                  {"jsonrpc": "2.0", "id": 2, "method": "ping"}])
    assert [g["id"] for g in got] == [1, 2]
    assert got[0]["result"]["protocolVersion"] == "2025-03-26"
    assert got[0]["result"]["capabilities"] == {"tools": {}}
    assert got[0]["result"]["serverInfo"]["name"] == "rco"
    assert got[1]["result"] == {}


def test_tools_list_names_the_five_tools():
    (got,) = _serve([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])
    tools = {t["name"]: t for t in got["result"]["tools"]}
    assert list(tools) == ["rco_map_for", "rco_touch", "rco_tests", "rco_suspects", "rco_doc_sync"]
    assert tools["rco_map_for"]["inputSchema"]["required"] == ["files"]
    assert all(t["inputSchema"]["properties"]["format"]["enum"] == ["markdown", "json"]
               for t in tools.values())


def test_each_tool_returns_its_command_output(tmp_path):
    repo = _repo(tmp_path)
    r = str(repo)
    got = _serve([
        _call(1, "rco_map_for", {"files": ["pkg/a.py"], "repo": r}),
        _call(2, "rco_touch", {"symbols": ["f"], "repo": r}),
        _call(3, "rco_tests", {"worktree": True, "repo": r}),
        _call(4, "rco_suspects", {"repo": r}),
        _call(5, "rco_doc_sync", {"repo": r}),
    ])
    want = [_cli(repo, "map", "--for", "pkg/a.py"),
            _cli(repo, "touch", "f"),
            _cli(repo, "tests", "--worktree", "--json"),  # tests: compact Markdown by default on the CLI; the MCP tool stays JSON
            _cli(repo, "suspects", "--json"),  # suspects: Markdown by default on the CLI; the MCP tool stays JSON
            _cli(repo, "map", "--doc-sync")]
    for g, w in zip(got, want):
        assert g["result"]["isError"] is False
        assert _steady(g["result"]["content"][0]["text"]) == w
    assert want[0].lstrip().startswith("#") and want[1].lstrip().startswith("#")  # Markdown
    json.loads(want[2].splitlines()[0])  # tests over MCP: JSON
    json.loads(want[3].splitlines()[0])  # suspects over MCP: JSON


def test_format_override(tmp_path):
    repo = _repo(tmp_path)
    got = _serve([_call(1, "rco_map_for", {"files": ["pkg/a.py"], "repo": str(repo),
                                           "format": "json"}),
                  _call(2, "rco_tests", {"worktree": True, "repo": str(repo),
                                         "format": "markdown"})])
    json.loads(got[0]["result"]["content"][0]["text"].splitlines()[0])
    assert got[1]["result"]["content"][0]["text"].lstrip().startswith("#")


def test_unmatched_touch_symbol_is_a_result(tmp_path):
    repo = _repo(tmp_path)
    (g,) = _serve([_call(1, "rco_touch", {"symbols": ["nope"], "repo": str(repo)})])
    assert g["result"]["isError"] is False
    assert "nope" in g["result"]["content"][0]["text"]


def test_bad_calls_are_errors(tmp_path):
    got = _serve([_call(1, "nope", {}),
                  _call(2, "rco_map_for", {}),
                  _call(3, "rco_touch", {"symbols": "f", "format": "xml"}),
                  {"jsonrpc": "2.0", "id": 4, "method": "resources/list"},
                  "not json",
                  {"jsonrpc": "1.0", "id": 6, "method": "ping"}])
    assert got[0]["result"]["isError"] is True
    assert got[1]["result"]["isError"] is True
    assert got[2]["result"]["isError"] is True
    assert got[3]["error"]["code"] == -32601
    assert got[4]["error"]["code"] == -32700
    assert got[5]["error"]["code"] == -32600


def test_cli_entry_and_help(capsys):
    from rco import cli
    assert cli.main(["mcp", "--help"]) == 0
    assert "--stdio" in capsys.readouterr().out


def test_doc_sync_mcp_tool_options(tmp_path):
    repo = _repo(tmp_path)
    r = str(repo)
    got = _serve([
        _call(1, "rco_doc_sync", {"repo": r}),
        _call(2, "rco_doc_sync", {"repo": r, "format": "json", "diff": True, "strict": True,
                                  "ignore": ["docs/**"]}),
        _call(3, "rco_doc_sync", {"repo": r, "diff": 123}),
    ])
    assert got[0]["result"]["isError"] is False
    assert got[0]["result"]["content"][0]["text"].lstrip().startswith("# rco doc sync")
    assert got[1]["result"]["isError"] is False
    payload = json.loads(got[1]["result"]["content"][0]["text"].splitlines()[0])
    assert payload["schema"] == "rco.docsync/1"
    assert payload["ignore"] == ["docs/**"]
    assert "diff" in payload
    assert got[2]["result"]["isError"] is True
