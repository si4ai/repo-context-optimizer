"""Local CLI telemetry: destinations, schema, privacy, and fail-open behavior."""
from __future__ import annotations

import argparse
import contextlib

import errno
import io
import json
import os
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import rco
from rco import cli, mcp
from rco.core import fixture, textio
from rco.measure import telemetry

SRC = str(Path(__file__).resolve().parents[2] / "src")
FIELDS = {"ts", "tool", "tool_version", "cmd", "exit_code", "duration_ms",
          "shown_bytes", "raw_bytes", "agent", "host"}


@pytest.fixture
def env(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    e = os.environ.copy()
    e["PYTHONPATH"] = SRC
    e["HOME"] = str(home)
    e["USERPROFILE"] = str(home)
    e["XDG_STATE_HOME"] = str(tmp_path / "state")
    e["LOCALAPPDATA"] = str(tmp_path / "state")
    e["RCO_CONCEPTS_CLASSIFIER_MODE"] = "off"
    e["RCO_SUSPECTS_CLASSIFIER_MODE"] = "off"
    for key in ("AED_TELEMETRY_PATH", "AED_AGENT", "MILL_DESK"):
        e.pop(key, None)
    return e


@pytest.fixture
def repo(tmp_path):
    root, _ = fixture.make_repo(tmp_path / "repo", {
        "pkg/__init__.py": "",
        "pkg/a.py": "def alpha(x: int) -> int:\n    return x + 1\n\n\ndef beta(x: int) -> int:\n    return alpha(x)\n",
    })
    return root


def run(env, cwd, *args, **changes):
    e = dict(env)
    for key, value in changes.items():
        if value is None:
            e.pop(key, None)
        else:
            e[key] = value
    return subprocess.run([sys.executable, "-m", "rco", *args], cwd=cwd, env=e,
                          input=b"", capture_output=True, timeout=60)


def events(path):
    data = Path(path).read_bytes()
    assert data.endswith(b"\n")
    assert b"\r" not in data
    rows = [json.loads(line) for line in data.decode("utf-8").splitlines()]
    for row in rows:
        assert set(row) == FIELDS
        assert row["ts"].endswith("Z")
        ts = datetime.fromisoformat(row["ts"].replace("Z", "+00:00"))
        assert ts.utcoffset().total_seconds() == 0
        assert abs((datetime.now(timezone.utc) - ts).total_seconds()) < 300
        assert row["tool"] == "rco"
        assert row["tool_version"] == rco.__version__
        assert isinstance(row["cmd"], str) and row["cmd"].startswith("rco")
        assert type(row["exit_code"]) is int
        assert type(row["duration_ms"]) is float and row["duration_ms"] >= 0
        assert row["duration_ms"] == round(row["duration_ms"], 2)
        assert type(row["shown_bytes"]) is int and row["shown_bytes"] >= 0
        assert type(row["raw_bytes"]) is int and row["raw_bytes"] >= row["shown_bytes"]
        assert isinstance(row["agent"], str)
        assert row["host"] == socket.gethostname()
    return rows


def default(tmp_path):
    return tmp_path / "state" / "aed" / "telemetry.jsonl"


@pytest.mark.parametrize("value", [None, ""])
def test_default_path_appends_one_event_per_invocation(tmp_path, env, repo, value):
    assert not default(tmp_path).parent.exists()
    first = run(env, repo, "map", "--for", "pkg/a.py", "--repo", str(repo), AED_TELEMETRY_PATH=value)
    second = run(env, repo, "tree", "--repo", str(repo), AED_TELEMETRY_PATH=value)
    assert first.returncode == 0, first.stderr
    rows = events(default(tmp_path))
    assert len(rows) == 2
    assert [r["cmd"] for r in rows] == ["rco map", "rco tree"]
    assert [r["exit_code"] for r in rows] == [first.returncode, second.returncode]
    assert [r["shown_bytes"] for r in rows] == [len(first.stdout), len(second.stdout)]
    assert [r["raw_bytes"] for r in rows] == [len(first.stdout), len(second.stdout)]
    assert rows[0]["agent"] == ""

    disabled = run(env, repo, "map", "--for", "pkg/a.py", "--repo", str(repo), AED_TELEMETRY_PATH="off")
    assert (disabled.returncode, disabled.stdout) == (first.returncode, first.stdout)


@pytest.mark.parametrize("platform", ["posix", "nt"])
def test_platform_default_paths(monkeypatch, tmp_path, platform):
    values = {}
    fake_os = SimpleNamespace(name=platform, environ=values, path=os.path, pathsep=os.pathsep)
    monkeypatch.setattr(telemetry, "os", fake_os)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    fallback = tmp_path / "home" / ".local" / "state" / "aed" / "telemetry.jsonl"
    assert telemetry.telemetry_path() == fallback
    key = "LOCALAPPDATA" if platform == "nt" else "XDG_STATE_HOME"
    other = "XDG_STATE_HOME" if platform == "nt" else "LOCALAPPDATA"
    values[other] = str(tmp_path / "other")
    assert telemetry.telemetry_path() == fallback
    values[key] = ""
    assert telemetry.telemetry_path() == fallback
    values[key] = str(tmp_path / "custom")
    assert telemetry.telemetry_path() == tmp_path / "custom" / "aed" / "telemetry.jsonl"


def test_home_fallback_in_cli(tmp_path, env):
    p = run(env, tmp_path, "--version", XDG_STATE_HOME=None, LOCALAPPDATA=None)
    assert p.returncode == 0
    rows = events(tmp_path / "home" / ".local" / "state" / "aed" / "telemetry.jsonl")
    assert len(rows) == 1
    assert rows[0]["shown_bytes"] == len(p.stdout)


@pytest.mark.parametrize("value", ["off", "0", "false", "none", " OFF ", "\tFalse\n", "NONE"])
def test_opt_out_creates_nothing(tmp_path, env, repo, monkeypatch, value):
    work = tmp_path / "work"
    work.mkdir()
    p = run(env, work, "map", "--for", "pkg/a.py", "--repo", str(repo),
            "--out", str(tmp_path / "report.md"), AED_TELEMETRY_PATH=value)
    assert p.returncode == 0, p.stderr
    assert not (tmp_path / "state").exists()
    assert not (tmp_path / "home" / ".local").exists()
    assert list(work.iterdir()) == []

    monkeypatch.setenv("AED_TELEMETRY_PATH", value)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    before = sys.stdout

    def forbidden():
        raise AssertionError("disabled telemetry collected host information")

    monkeypatch.setattr(telemetry.socket, "gethostname", forbidden)
    assert telemetry.telemetry_path() is None
    assert cli.main(["--version"]) == 0
    assert sys.stdout is before
    assert not (tmp_path / "state").exists()


def test_custom_override_and_agent(tmp_path, env):
    path = tmp_path / "nested" / "custom.jsonl"
    p = run(env, tmp_path, "--version", AED_TELEMETRY_PATH=str(path),
            AED_AGENT="agent-a", MILL_DESK="desk-b")
    assert p.returncode == 0
    p = run(env, tmp_path, "--version", AED_TELEMETRY_PATH=str(path),
            AED_AGENT="", MILL_DESK="desk-b")
    assert p.returncode == 0
    assert [r["agent"] for r in events(path)] == ["agent-a", "desk-b"]
    assert not (tmp_path / "state").exists()


def test_override_uses_first_nonempty_entry_and_expands_home(tmp_path, env):
    second = tmp_path / "second.jsonl"
    value = os.pathsep.join(["", os.path.join("~", "first.jsonl"), str(second)])
    p = run(env, tmp_path, "--version", AED_TELEMETRY_PATH=value)
    assert p.returncode == 0
    assert len(events(tmp_path / "home" / "first.jsonl")) == 1
    assert not second.exists()
    assert not default(tmp_path).exists()


def test_budget_records_unbudgeted_bytes(tmp_path, env, repo):
    path = tmp_path / "budget.jsonl"
    args = ("map", "--for", "pkg/a.py", "--repo", str(repo), "--json")
    full = run(env, repo, *args, AED_TELEMETRY_PATH=str(path))
    capped = run(env, repo, *args, "--max-tokens", "1", AED_TELEMETRY_PATH=str(path))
    assert full.returncode == capped.returncode == 0
    a, b = events(path)
    assert a["shown_bytes"] == a["raw_bytes"] == len(full.stdout)
    assert b["shown_bytes"] == len(capped.stdout)
    assert b["raw_bytes"] == len(full.stdout)


def test_reports_written_to_files_emit_no_stdout(tmp_path, env, repo):
    out = tmp_path / "report.json"
    p = run(env, repo, "map", "--for", "pkg/a.py", "--repo", str(repo), "--out", str(out),
            "--max-tokens", "1")
    assert p.returncode == 0
    row = events(default(tmp_path))[0]
    assert out.exists()
    assert row["shown_bytes"] == row["raw_bytes"] == len(p.stdout) == 0


@pytest.mark.parametrize("args", [
    ["unknown-secret-value", "--token", "private-token"],
    ["map", "--no-such-option", "private-token"],
    [],
])
def test_errors_never_record_arguments(tmp_path, env, args):
    p = run(env, tmp_path, *args)
    assert p.returncode == 2
    row = events(default(tmp_path))[0]
    assert row["exit_code"] == 2
    assert row["cmd"] == ("rco map" if args and args[0] == "map" else "rco")
    data = default(tmp_path).read_bytes()
    assert b"private-token" not in data
    assert b"unknown-secret-value" not in data


def test_help_never_mentions_telemetry(tmp_path, env):
    for name in [None, *cli.ROUTES]:
        parser = cli.make_parser()
        if name is not None:
            sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
            parser = sub.choices[name]
        help_text = parser.format_help().lower()
        assert "aed_telemetry" not in help_text
        assert "telemetry.jsonl" not in help_text
        assert "--telemetry" not in help_text
        for action in parser._actions:
            assert "telemetry" not in " ".join(action.option_strings).lower()
    for args in (["--help"], ["map", "--help"]):
        p = run(env, tmp_path, *args)
        assert p.returncode == 0
        assert b"AED_TELEMETRY_PATH" not in p.stdout + p.stderr
        assert b"telemetry.jsonl" not in p.stdout + p.stderr
    rows = events(default(tmp_path))
    assert [r["cmd"] for r in rows] == ["rco", "rco map"]
    assert all(r["shown_bytes"] > 0 for r in rows)


@pytest.mark.parametrize("kind", ["directory", "file-parent"])
def test_unwritable_path_does_not_change_cli(tmp_path, env, repo, kind):
    blocker = tmp_path / "blocker"
    if kind == "directory":
        blocker.mkdir()
        path = blocker
    else:
        blocker.write_bytes(b"not a directory")
        path = blocker / "child" / "telemetry.jsonl"
    args = ("map", "--for", "pkg/a.py", "--repo", str(repo))
    base = run(env, repo, *args, AED_TELEMETRY_PATH="off")
    failed = run(env, repo, *args, AED_TELEMETRY_PATH=str(path))
    assert (failed.returncode, failed.stdout) == (base.returncode, base.stdout)
    assert failed.returncode == 0

    error = run(env, repo, "unknown-command", AED_TELEMETRY_PATH=str(path))
    error_base = run(env, repo, "unknown-command", AED_TELEMETRY_PATH="off")
    assert (error.returncode, error.stdout, error.stderr) == (
        error_base.returncode, error_base.stdout, error_base.stderr)


@pytest.mark.parametrize("code", [errno.EACCES, errno.EROFS, errno.ENOSPC])
def test_write_errors_are_silent(tmp_path, monkeypatch, capsys, code):
    path = tmp_path / "events.jsonl"
    monkeypatch.setenv("AED_TELEMETRY_PATH", str(path))
    from rco.measure import events as event_log
    real_open = event_log._open_append

    def fail(file):
        # Every platform opens the telemetry file through this helper.
        if os.fspath(file) == os.fspath(path):
            raise OSError(code, os.strerror(code))
        return real_open(file)

    monkeypatch.setattr(event_log, "_open_append", fail)
    before = sys.stdout
    assert cli.main(["--version"]) == 0
    assert sys.stdout is before
    captured = capsys.readouterr()
    assert captured.out.strip() == f"rco {rco.__version__}"
    assert captured.err == ""
    assert not path.exists()


def test_directory_creation_and_collection_errors_are_silent(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AED_TELEMETRY_PATH", str(tmp_path / "missing" / "events.jsonl"))

    def fail(*args, **kwargs):
        raise PermissionError("denied")

    with monkeypatch.context() as m:
        m.setattr(Path, "mkdir", fail)
        assert cli.main(["--version"]) == 0
    with monkeypatch.context() as m:
        m.setattr(telemetry.socket, "gethostname", fail)
        assert cli.main(["--version"]) == 0
    with monkeypatch.context() as m:
        m.setattr(telemetry, "telemetry_path", fail)
        assert cli.main(["--version"]) == 0
    assert capsys.readouterr().err == ""
    assert not (tmp_path / "missing").exists()


def test_utf8_record_and_unicode_output(tmp_path, monkeypatch):
    path = tmp_path / "unicode.jsonl"
    monkeypatch.setenv("AED_TELEMETRY_PATH", str(path))
    agent = "agent-\u00e9-\udcff"
    monkeypatch.setenv("AED_AGENT", agent)

    def command(argv=None):
        textio.Output.stdout("\u00e9\n")
        return 0

    before = sys.stdout
    out, err = mcp._Sink(), mcp._Sink()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        assert telemetry.recorded({"map": None})(command)(["map"]) == 0
    assert sys.stdout is before
    row = events(path)[0]
    assert row["agent"] == agent
    assert row["shown_bytes"] == len(out.buffer.getvalue())


def test_internal_errors_are_recorded(tmp_path, monkeypatch, capsys):
    path = tmp_path / "errors.jsonl"
    monkeypatch.setenv("AED_TELEMETRY_PATH", str(path))

    def fail(args):
        raise RuntimeError("broken")

    monkeypatch.setattr(cli, "run", fail)
    monkeypatch.delenv("RCO_DEBUG", raising=False)
    code, _, err = mcp.run_cli(["map", "--for", "pkg/a.py"])
    assert code == 3
    assert "internal error" in err
    monkeypatch.setenv("RCO_DEBUG", "1")
    before = sys.stdout
    with pytest.raises(RuntimeError, match="broken"):
        cli.main(["map", "--for", "pkg/a.py"])
    assert sys.stdout is before
    assert [r["exit_code"] for r in events(path)] == [3, 1]


def test_mcp_records_nested_commands_separately(tmp_path, env, repo):
    request = {
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "rco_map_for", "arguments": {"repo": str(repo), "files": ["pkg/a.py"]}},
    }
    p = subprocess.run([sys.executable, "-m", "rco", "mcp"], input=(json.dumps(request) + "\n").encode(),
                       cwd=repo, env=env, capture_output=True, timeout=60)
    assert p.returncode == 0, p.stderr
    rows = events(default(tmp_path))
    assert rows[-1]["cmd"] == "rco mcp"
    assert rows[-1]["shown_bytes"] == len(p.stdout)
    assert [r["cmd"] for r in rows] == ["rco map", "rco mcp"]
    assert rows[0]["shown_bytes"] > 0


def test_default_windows_stdout_counts_crlf(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    monkeypatch.setenv("AED_TELEMETRY_PATH", str(path))
    monkeypatch.setattr(telemetry, "os", SimpleNamespace(**{**vars(os), "name": "nt"}))
    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding="utf-8", newline="\r\n")
    monkeypatch.setattr(sys, "__stdout__", stream)

    def command(argv=None):
        sys.stdout.write("first\nsecond\n")
        sys.stdout.flush()
        sys.stdout.buffer.write(b"binary\n")
        return 0

    with contextlib.redirect_stdout(stream):
        assert telemetry.recorded({"map": None})(command)(["map"]) == 0
    stream.flush()
    data = buffer.getvalue()
    assert data == b"first\r\nsecond\r\nbinary\n"
    assert events(path)[0]["shown_bytes"] == len(data)
