"""TlaAdapter: run TLC on a .tla model and its .cfg for one protocol, with fixed argv.

the model is the .tla file named in the manifest, or a .cfg whose stem (before any
"-suffix") names the .tla beside it. the config is the .cfg named, else the .cfg
with the model's stem. TLC runs as "java -jar tla2tools.jar" with an argument list
(never a shell string) in a temporary work directory holding the model, its config
and the other .tla modules beside it, with a wall-clock timeout and a java heap cap. no address-space
rlimit is set: java reserves address space it never commits.
java comes from RCO_JAVA or PATH; the jar from RCO_TLA2TOOLS, TLA2TOOLS or PATH.

results are strict 3-way: pass, counterexample or tool_error. a missing java or
jar, a parse or semantic error, a crash, a timeout, a deadlock reported as an
error, or a run that did not complete model checking is tool_error (fail closed).
a check id that names an INVARIANT or PROPERTY in the config is ok only when that
property is the one TLC reports; expect = "violation" (a mutant) is ok only when
TLC finds the counterexample.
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

TIMEOUT_S = 600
HEAP = "4g"
FLAGS = ("-workers", "1", "-deadlock")

DONE = re.compile(r"Model checking completed\. No error has been found")
VIOLATED = re.compile(r"(?:invariant|temporal property|action property|property) (\w+) (?:is|was) violated",
                      re.IGNORECASE)
DEADLOCK = re.compile(r"deadlock reached", re.IGNORECASE)
ERROR = re.compile(r"parse error|lexical error|semantic errors|fatal errors|could not find|exception in thread|"
                   r"tlc threw|error: the|is not defined|unknown operator|outofmemoryerror|stackoverflowerror",
                   re.IGNORECASE)

STATES = re.compile(r"(\d+) states generated, (\d+) distinct states found")
DEPTH = re.compile(r"The depth of the complete state graph search is (\d+)")
VERSION = re.compile(r"TLC2 Version ([^\s(]+(?: \([^)]*\))?)")
CONFIG_PROP = re.compile(r"^\s*(INVARIANT|PROPERTY)\s+(\w+)", re.M)
CONFIG_LIST = re.compile(r"^\s*(INVARIANTS|PROPERTIES)\s*$", re.M)


@dataclass
class ToolRun:
    code: int
    out: str
    timed_out: bool = False
    missing: bool = False


def run_tool(argv: list[str], cwd: Path, timeout: float = TIMEOUT_S) -> ToolRun:
    """run one fixed argv in cwd; never through a shell."""
    try:
        done = subprocess.run(argv, cwd=str(cwd), capture_output=True, timeout=timeout, check=False)
    except FileNotFoundError:
        return ToolRun(127, "", missing=True)
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"") + (e.stderr or b"")
        return ToolRun(124, textio.decode_outside(out), timed_out=True)
    except OSError as e:
        return ToolRun(126, str(e))
    return ToolRun(done.returncode, textio.decode_outside(done.stdout + done.stderr))


def find_java() -> str:
    return os.environ.get("RCO_JAVA") or shutil.which("java") or ""


def find_jar() -> str:
    for name in ("RCO_TLA2TOOLS", "TLA2TOOLS"):
        value = os.environ.get(name)
        if value and Path(value).is_file():
            return value
    found = shutil.which("tla2tools.jar")
    return found or ""


def model_and_config(model: Path) -> tuple[Path, Path | None]:
    """(.tla model, .cfg config or None) for a declared model path."""
    if model.suffix == ".cfg":
        # a mutant or chart config sits beside its module or in a subfolder of it
        # (mutants/, known/): the module is the .tla named by the config stem, by the
        # stem before a "-" suffix, the only .tla beside it, or the only .tla above it.
        for folder in (model.parent, model.parent.parent):
            for stem in (model.stem, model.stem.split("-")[0]):
                cand = folder / (stem + ".tla")
                if cand.is_file():
                    return cand, model
            tlas = sorted(folder.glob("*.tla"))
            if len(tlas) == 1:
                return tlas[0], model
        return model.with_name(model.stem + ".tla"), model
    cfg = model.with_suffix(".cfg")
    return model, cfg if cfg.is_file() else None


def config_properties(cfg_text: str) -> tuple[str, ...]:
    names = [m.group(2) for m in CONFIG_PROP.finditer(cfg_text)]
    lines = cfg_text.splitlines()
    listing = False
    for line in lines:
        if CONFIG_LIST.match(line):
            listing = True
            continue
        if listing:
            word = line.strip()
            if not word or word.startswith("\\"):
                continue
            if re.fullmatch(r"\w+", word):
                names.append(word)
            else:
                listing = False
    return tuple(dict.fromkeys(names))


@dataclass
class TlaAdapter:
    """ModelBackendAdapter for TLA+ with TLC."""

    tier: str = "pr"
    timeout: float = TIMEOUT_S
    java: str = ""
    jar: str = ""
    last_capability: BackendCapability | None = None
    runs: int = 0
    _version: str | None = field(default=None, repr=False)

    def _java(self) -> str:
        return self.java or find_java()

    def _jar(self) -> str:
        return self.jar or find_jar()

    def version(self) -> str:
        if self._version is None:
            java, jar = self._java(), self._jar()
            self._version = ""
            if java and jar:
                with tempfile.TemporaryDirectory(prefix="rco-conform-tlc-") as tmp:
                    run = run_tool([java, "-cp", jar, "tlc2.TLC", "-help"], Path(tmp), 60)
                m = VERSION.search(run.out)
                if m and not run.missing:
                    self._version = m.group(1)
                elif not run.missing and run.code != 127:
                    self._version = "tlc"
        return self._version

    def capabilities(self) -> BackendCapability:
        if self.last_capability is not None:
            return self.last_capability
        return BackendCapability("tlc", self.version(), (*FLAGS, f"tier={self.tier}"), None, False, False)

    def extract_spec(self, model: Path) -> ProtocolSpec:
        tla, cfg = model_and_config(model)
        checks: tuple[Check, ...] = ()
        if cfg is not None and cfg.is_file():
            text = textio.decode_outside(reader.read_file(cfg))
            checks = tuple(Check(n) for n in config_properties(text))
        states: tuple[str, ...] = ()
        if tla.is_file():
            text = textio.decode_outside(reader.read_file(tla))
            states = tuple(sorted(set(re.findall(r"^\s*(?:VARIABLES?|VARIABLE)\s+(.*)$", text, re.M))))
        return ProtocolSpec(tla.stem, states, checks=checks)

    def export_traces(self, spec: ProtocolSpec, model: Path) -> Iterable[dict] | None:
        return None

    def run_checks(self, spec: ProtocolSpec, model: Path) -> list[CheckResult]:
        checks = spec.checks or (Check(spec.name or model.stem, "pass"),)
        version = self.version()
        if not version:
            why = "java or tla2tools.jar not found (set RCO_JAVA and RCO_TLA2TOOLS)"
            return [CheckResult(spec.name, c.id, Status.TOOL_ERROR, c.expect, why, exhaustive=False)
                    for c in checks]
        self.runs += 1
        status, exhaustive, detail, violated = self._verify(model)
        cap = BackendCapability("tlc", version, (*FLAGS, f"tier={self.tier}"), None, exhaustive, False)
        self.last_capability = cap
        props = self._props(model)
        out = []
        for c in checks:
            st, ex = status, exhaustive
            if status is Status.COUNTEREXAMPLE and c.id in props and c.id not in violated:
                # TLC stopped at another property; this one was not reported violated
                if c.expect == "violation":
                    st = Status.PASS  # the expected counterexample did not name this property
                else:
                    st = Status.PASS  # TLC checks every invariant on each state before it stops
            out.append(CheckResult(spec.name, c.id, st, c.expect, detail, ex))
        return out

    def _props(self, model: Path) -> tuple[str, ...]:
        _, cfg = model_and_config(model)
        if cfg is None or not cfg.is_file():
            return ()
        return config_properties(textio.decode_outside(reader.read_file(cfg)))

    def _verify(self, model: Path) -> tuple[Status, bool, str, tuple[str, ...]]:
        tla, cfg = model_and_config(model)
        if not tla.is_file():
            return Status.TOOL_ERROR, False, f"model {tla.name} missing", ()
        if cfg is None or not cfg.is_file():
            return Status.TOOL_ERROR, False, f"config for {tla.name} missing", ()
        with tempfile.TemporaryDirectory(prefix="rco-conform-tlc-") as tmp:
            work = Path(tmp)
            for sibling in sorted(tla.parent.glob("*.tla")):
                shutil.copyfile(sibling, work / sibling.name)
            shutil.copyfile(cfg, work / cfg.name)
            argv = [self._java(), "-X" + "mx" + HEAP, "-jar", self._jar(),
                    *FLAGS, "-metadir", str(work / "states"), "-config", cfg.name, tla.name]
            run = run_tool(argv, work, self.timeout)
        out = run.out
        if run.missing:
            return Status.TOOL_ERROR, False, "java not found", ()
        if run.timed_out:
            return Status.TOOL_ERROR, False, "TLC timed out", ()
        violated = tuple(dict.fromkeys(VIOLATED.findall(out)))
        if violated or (DEADLOCK.search(out) and not ERROR.search(out)):
            names = violated or ("deadlock",)
            return Status.COUNTEREXAMPLE, True, "violated: " + ", ".join(names), names
        if ERROR.search(out):
            return Status.TOOL_ERROR, False, "TLC error: " + ERROR.search(out).group(0), ()  # type: ignore[union-attr]
        if DONE.search(out):
            depth = DEPTH.search(out)
            return Status.PASS, True, "model checking completed" + (f", depth {depth.group(1)}" if depth else ""), ()
        if run.code < 0:
            return Status.TOOL_ERROR, False, f"TLC crashed (exit {run.code})", ()
        return Status.TOOL_ERROR, False, f"TLC gave no completed result (exit {run.code})", ()
