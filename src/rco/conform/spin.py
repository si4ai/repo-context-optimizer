"""SpinAdapter: run SPIN (spin, gcc, pan) for one protocol with fixed argv.

Every tool runs as an argument list (never a shell string) in a temporary work
directory, with a wall-clock timeout and an address-space cap. The manifest only
names the model, defines (NAME=VALUE) and checks; it never names a command.

results are strict 3-way: pass, counterexample, or tool_error. A missing spin or
gcc, a crash, a timeout, a depth limit, an out-of-memory stop, or a search that
was not exhaustive is tool_error (fail closed). A check whose expectation is
"violation" (a mutant) is ok only when pan finds the counterexample.

liveness: with kind "auto" the adapter compiles without -DSAFETY and runs pan -a
when the generated verifier has a never claim or accept labels, so acceptance
cycles are checked; otherwise it compiles with -DSAFETY. kind "liveness" and
kind "safety" force one or the other.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from rco.conform.adapters import BackendCapability
from rco.conform.results import CheckResult, Status
from rco.conform.spec import Check, ProtocolSpec
from rco.core import reader, textio

try:  # POSIX only; Windows runs without an address-space cap
    import resource
except ImportError:  # pragma: no cover - Windows
    resource = None  # type: ignore[assignment]

TIMEOUT_S = 600
MEMORY_BYTES = 6 * 1024 ** 3
MAX_DEPTH = 10_000_000
SEARCH_DEPTH = 100_000
FLAGS = ("-a", f"-m{SEARCH_DEPTH}")

NOT_EXHAUSTIVE = re.compile(
    r"max search depth too small|out of memory|insufficient memory|BITSTATE|HASHCOMP|search not completed",
    re.IGNORECASE,
)
ERRORS = re.compile(r"errors:\s*(\d+)")
DEPTH = re.compile(r"depth reached\s+(\d+)")
PROP = re.compile(r"^[pP]?(\d+)$")
INCLUDE = re.compile(r'^\s*#include\s+"([^"]+)"', re.MULTILINE)
VERSION = re.compile(r"Spin Version\s+(\S+)")


@dataclass
class ToolRun:
    code: int
    out: str
    timed_out: bool = False
    missing: bool = False


def _limits() -> None:  # pragma: no cover - runs in the child
    if resource is not None:
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def run_tool(argv: list[str], cwd: Path, timeout: float = TIMEOUT_S) -> ToolRun:
    """run one fixed argv in cwd; never through a shell."""
    try:
        done = subprocess.run(
            argv, cwd=str(cwd), capture_output=True, timeout=timeout, check=False,
            preexec_fn=_limits if os.name == "posix" else None,
        )
    except FileNotFoundError:
        return ToolRun(127, "", missing=True)
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"") + (e.stderr or b"")
        return ToolRun(124, textio.decode_outside(out), timed_out=True)
    except OSError as e:
        return ToolRun(126, str(e))
    return ToolRun(done.returncode, textio.decode_outside(done.stdout + done.stderr))


def model_files(model: Path) -> list[Path]:
    """the model and the files it includes with #include "..." (relative to its folder)."""
    seen: list[Path] = []
    todo = [model]
    while todo:
        path = todo.pop(0)
        if path in seen or not path.is_file():
            continue
        seen.append(path)
        text = textio.decode_outside(reader.read_file(path))
        for inc in INCLUDE.findall(text):
            todo.append((path.parent / inc).resolve())
    return seen


LIVENESS_SOURCE = re.compile(r"(^|[^\w])(ltl|never)\b|^\s*\w*accept\w*\s*:", re.MULTILINE)


def needs_liveness(model_text: str) -> bool:
    """the model has an ltl formula, a never claim, or accept labels. The acceptance
    search also finds safety violations, so a false positive only costs time."""
    return bool(LIVENESS_SOURCE.search(model_text))


@dataclass
class SpinAdapter:
    """ModelBackendAdapter for SPIN."""

    defines: tuple[str, ...] = ()
    tier: str = "pr"
    timeout: float = TIMEOUT_S
    spin: str = "spin"
    cc: str = "gcc"
    cache: object | None = None
    last_capability: BackendCapability | None = None
    runs: int = 0
    hits: int = 0
    _version: str | None = field(default=None, repr=False)

    # --- capabilities -------------------------------------------------------
    def version(self) -> str:
        if self._version is None:
            try:
                done = subprocess.run([self.spin, "-V"], capture_output=True, timeout=30, check=False)
                text = textio.decode_outside(done.stdout + done.stderr)
                m = VERSION.search(text)
                self._version = m.group(1) if m and done.returncode == 0 else ""
            except (OSError, subprocess.TimeoutExpired):
                self._version = ""
        return self._version

    def flags(self) -> tuple[str, ...]:
        return (*FLAGS, *(f"-D{d}" for d in self.defines), f"tier={self.tier}")

    def capabilities(self) -> BackendCapability:
        if self.last_capability is not None:
            return self.last_capability
        return BackendCapability("spin", self.version(), self.flags(), None, False, False)

    # --- spec -----------------------------------------------------------------
    def extract_spec(self, model: Path) -> ProtocolSpec:
        text = textio.decode_outside(reader.read_file(model)) if model.is_file() else ""
        states = tuple(sorted(set(re.findall(r"^\s*(?:mtype|byte|bool|bit)\s+(\w+)", text, re.MULTILINE))))
        return ProtocolSpec(model.stem, states)

    def export_traces(self, spec: ProtocolSpec, model: Path) -> Iterable[dict] | None:
        return None

    # --- checks ---------------------------------------------------------------
    def run_checks(self, spec: ProtocolSpec, model: Path) -> list[CheckResult]:
        checks = spec.checks or (Check(spec.name or model.stem, "pass"),)
        version = self.version()
        if not version:
            return [CheckResult(spec.name, c.id, Status.TOOL_ERROR, c.expect,
                                f"{self.spin} not found or not runnable", exhaustive=False) for c in checks]
        if shutil.which(self.cc) is None:
            return [CheckResult(spec.name, c.id, Status.TOOL_ERROR, c.expect,
                                f"C compiler {self.cc} not found", exhaustive=False) for c in checks]
        return [self._one(spec, model, c, version) for c in checks]

    def _key(self, model: Path, check: Check, version: str, defines: list[str]) -> str:
        from rco.conform import cache as cache_mod
        blobs = []
        for path in model_files(model):
            blobs.append(textio.encode_outside(path.name) + b"\0" + reader.read_file(path))
        return cache_mod.key(b"\0".join(blobs), version, [*self.flags(), *defines, check.id, check.kind])

    def _one(self, spec: ProtocolSpec, model: Path, check: Check, version: str) -> CheckResult:
        defines = [f"-D{d}" for d in self.defines]
        m = PROP.match(check.id)
        if m and not any(d.split("=")[0] == "PROP" for d in self.defines):
            defines.append(f"-DPROP={int(m.group(1))}")
        cache = self.cache
        key = ""
        if cache is not None:
            key = self._key(model, check, version, defines)
            hit = cache.get(key)  # type: ignore[attr-defined]
            if hit is not None:
                self.hits += 1
                return CheckResult(spec.name, check.id, Status(hit["status"]), check.expect,
                                   hit.get("detail", ""), bool(hit.get("exhaustive", False)))
        self.runs += 1
        result, cap = self._verify(spec, model, check, defines, version)
        self.last_capability = cap
        if cache is not None and result.status is not Status.TOOL_ERROR:
            cache.put(key, {"status": result.status.value, "detail": result.detail,  # type: ignore[attr-defined]
                            "exhaustive": result.exhaustive})
        return result

    def _verify(self, spec: ProtocolSpec, model: Path, check: Check, defines: list[str],
                version: str) -> tuple[CheckResult, BackendCapability]:
        name = spec.name

        def err(detail: str, depth: int | None = None) -> tuple[CheckResult, BackendCapability]:
            cap = BackendCapability("spin", version, (*FLAGS, *defines), depth, False, False)
            return CheckResult(name, check.id, Status.TOOL_ERROR, check.expect, detail, exhaustive=False), cap

        with tempfile.TemporaryDirectory(prefix="rco-conform-spin-") as tmp:
            work = Path(tmp)
            for path in model_files(model):
                shutil.copyfile(path, work / path.name)
            local = work / model.name
            spin = run_tool([self.spin, *defines, "-a", local.name], work, self.timeout)
            if spin.missing:
                return err(f"{self.spin} not found")
            if spin.timed_out:
                return err("spin timed out")
            if spin.code != 0 or not (work / "pan.c").is_file():
                return err(f"spin failed (exit {spin.code})")
            source = "\n".join(textio.decode_outside(reader.read_file(pth)) for pth in model_files(model))
            liveness = check.kind == "liveness" or (check.kind == "auto" and needs_liveness(source))
            gcc_argv = [self.cc, "-O2", "-w", *([] if liveness else ["-DSAFETY"]), "-o", "pan", "pan.c"]
            gcc = run_tool(gcc_argv, work, self.timeout)
            if gcc.missing:
                return err(f"C compiler {self.cc} not found")
            if gcc.timed_out:
                return err("gcc timed out")
            if gcc.code != 0 or not (work / "pan").is_file():
                return err(f"gcc failed (exit {gcc.code})")
            pan_argv = ["./pan", *(["-a"] if liveness else []), f"-m{SEARCH_DEPTH}"]
            pan = run_tool(pan_argv, work, self.timeout)
            if pan.timed_out:
                return err("pan timed out")
            out = pan.out
            depth_m = DEPTH.search(out)
            depth = int(depth_m.group(1)) if depth_m else None
            errors = ERRORS.findall(out)
            if pan.code < 0 or pan.code >= 125:
                return err(f"pan crashed (exit {pan.code})", depth)
            if not errors:
                return err(f"pan gave no result (exit {pan.code})", depth)
            count = int(errors[-1])
            flags = (*FLAGS, *defines, "liveness" if liveness else "safety")
            if NOT_EXHAUSTIVE.search(out) and count == 0:
                cap = BackendCapability("spin", version, flags, depth, False, False)
                why = NOT_EXHAUSTIVE.search(out).group(0)  # type: ignore[union-attr]
                return CheckResult(name, check.id, Status.TOOL_ERROR, check.expect,
                                   f"search not exhaustive: {why}", exhaustive=False), cap
            if re.search(r"max search depth too small|out of memory|insufficient memory", out, re.IGNORECASE):
                cap = BackendCapability("spin", version, flags, depth, False, False)
                return CheckResult(name, check.id, Status.TOOL_ERROR, check.expect,
                                   "search not exhaustive: depth or memory limit", exhaustive=False), cap
            status = Status.PASS if count == 0 else Status.COUNTEREXAMPLE
            cap = BackendCapability("spin", version, flags, depth, True, False)
            return CheckResult(name, check.id, status, check.expect,
                               f"{'liveness' if liveness else 'safety'} search, depth {depth}",
                               exhaustive=True), cap
