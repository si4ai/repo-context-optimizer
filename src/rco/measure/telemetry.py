"""Local, fail-open JSONL telemetry for rco CLI invocations."""
from __future__ import annotations

import contextvars
import functools
import os
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from rco import __version__
from rco.core import textio

DISABLED = {"off", "0", "false", "none"}


def telemetry_path() -> Path | None:
    """The destination of this invocation, or None when disabled."""
    value = os.environ.get("AED_TELEMETRY_PATH", "")
    if value.strip().lower() in DISABLED:
        return None
    if value:
        for entry in value.split(os.pathsep):
            if entry.strip():
                return Path(os.path.expanduser(entry.strip()))
    key = "LOCALAPPDATA" if os.name == "nt" else "XDG_STATE_HOME"
    base = os.environ.get(key) or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(base) / "aed" / "telemetry.jsonl"


class _BinaryCounter:
    def __init__(self, stream: Any, counter: "_Counter") -> None:
        self._stream = stream
        self._counter = counter

    def write(self, data: Any) -> Any:
        written = self._stream.write(data)
        try:
            self._counter.shown += len(data) if written is None else int(written)
        except Exception:  # noqa: BLE001 - counting never changes output
            pass
        return written

    def writelines(self, lines: Any) -> None:
        for line in lines:
            self.write(line)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


class _Counter:
    """count bytes forwarded to stdout."""

    def __init__(self, stream: Any) -> None:
        self.stream = stream
        self.shown = 0
        self.saved = 0

    @property
    def buffer(self) -> _BinaryCounter:
        return _BinaryCounter(self.stream.buffer, self)

    def write(self, value: str) -> Any:
        written = self.stream.write(value)
        try:
            part = value if written is None else value[:written]
            if os.name == "nt" and self.stream is sys.__stdout__:
                # default Windows stdout translates each newline to CRLF.
                part = part.replace("\n", "\r\n")
            n = len(textio.display_bytes(part))
            self.shown += n
        except Exception:  # noqa: BLE001 - counting never changes output
            pass
        return written

    def writelines(self, lines: Any) -> None:
        for line in lines:
            self.write(line)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stream, name)


_current: contextvars.ContextVar[_Counter | None] = contextvars.ContextVar("rco_telemetry", default=None)


def record_report(original: bytes, emitted: bytes) -> None:
    """record the byte count removed by the output budget."""
    try:
        counter = _current.get()
        if counter is not None:
            counter.saved += max(0, len(original) - len(emitted))
    except Exception:  # noqa: BLE001 - telemetry never changes the command
        pass


def command_name(argv: Sequence[str], known: Any) -> str:
    """Only the known command name; arguments are never recorded."""
    if argv and argv[0] in known:
        return f"rco {argv[0]}"
    return "rco"


class TelemetryLog:
    """Append one UTF-8 JSON line per invocation."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def write(self, cmd: str, exit_code: int, duration_ms: float, counter: _Counter | None) -> None:
        try:
            shown = counter.shown if counter is not None else 0
            raw = shown + (counter.saved if counter is not None else 0)
            event = {
                "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "tool": "rco",
                "tool_version": __version__,
                "cmd": cmd,
                "exit_code": int(exit_code),
                "duration_ms": round(float(duration_ms), 2),
                "shown_bytes": int(shown),
                "raw_bytes": int(raw),
                "agent": os.environ.get("AED_AGENT") or os.environ.get("MILL_DESK") or "",
                "host": socket.gethostname(),
            }
            data = textio.json_bytes(event, separators=(",", ":")) + b"\n"
            self.path.parent.mkdir(parents=True, exist_ok=True)
            from rco.measure.events import _open_append
            fd = _open_append(self.path)
            try:
                view = memoryview(data)
                while view:
                    n = os.write(fd, view)
                    if n <= 0:
                        raise OSError("telemetry write made no progress")
                    view = view[n:]
            finally:
                os.close(fd)
        except Exception:  # noqa: BLE001 - fail open
            pass


def recorded(known: Any) -> Callable[[Callable[..., int]], Callable[..., int]]:
    """record each CLI invocation without changing its result."""
    def decorate(fn: Callable[..., int]) -> Callable[..., int]:
        @functools.wraps(fn)
        def wrapper(argv: Sequence[str] | None = None) -> int:
            path = None
            counter = None
            token = None
            cmd = "rco"
            start = 0.0
            try:
                path = telemetry_path()
                if path is not None:
                    av = sys.argv[1:] if argv is None else argv
                    cmd = command_name(av, known)
                    start = time.perf_counter()
                    if sys.stdout is not None:
                        counter = _Counter(sys.stdout)
                        token = _current.set(counter)
                        sys.stdout = counter
            except Exception:  # noqa: BLE001 - fail open
                try:
                    if counter is not None and sys.stdout is counter:
                        sys.stdout = counter.stream
                    if token is not None:
                        _current.reset(token)
                except Exception:  # noqa: BLE001
                    pass
                path = None
            if path is None:
                # A disabled nested invocation must not add report sizes to its parent.
                nested = _current.get()
                if nested is None:
                    return fn(argv)
                disabled_token = _current.set(None)
                try:
                    return fn(argv)
                finally:
                    _current.reset(disabled_token)
            code = 1
            try:
                result = fn(argv)
                code = int(result)
                return result
            except SystemExit as e:
                code = 0 if e.code is None else (e.code if isinstance(e.code, int) else 1)
                raise
            except KeyboardInterrupt:
                code = 130
                raise
            finally:
                try:
                    if counter is not None and sys.stdout is counter:
                        sys.stdout = counter.stream
                except Exception:  # noqa: BLE001
                    pass
                try:
                    if token is not None:
                        _current.reset(token)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    TelemetryLog(path).write(cmd, code, (time.perf_counter() - start) * 1000, counter)
                except Exception:  # noqa: BLE001 - fail open
                    pass
        return wrapper
    return decorate
