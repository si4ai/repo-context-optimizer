"""One conform run: load the manifest, compare it with the base, ask backends."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from rco.conform import manifest as mf, traces, weaken
from rco.conform.adapters import BACKENDS, BackendRegistry
from rco.conform.results import CheckResult, Finding, RunSummary, Status
from rco.core import reader, textio
from rco.core.output import Exit, UsageError, write_atomic


@dataclass
class RunOutcome:
    summary: RunSummary
    weakenings: list[weaken.ManifestWeakening]
    exit: Exit
    log: str


def _git_show(repo: Path, rev: str, path: str) -> str | None:
    done = textio.run_outside(["git", "-C", str(repo), "show", f"{rev}:{path}"])
    return textio.decode_outside(done.stdout) if done.returncode == 0 else None


def _rev_exists(repo: Path, rev: str) -> bool:
    done = textio.run_outside(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", rev + "^{commit}"])
    return done.returncode == 0


def _check_protocol(decl: mf.ProtocolDecl, repo: Path, backends: BackendRegistry,
                    summary: RunSummary) -> None:
    if decl.mode == "legacy":
        summary.skipped.append(decl.name)
        return
    summary.checked.append(decl.name)
    backend = backends.get(decl.backend) if decl.backend else None
    results: list[CheckResult]
    if backend is None:
        detail = f"no backend {decl.backend!r}" if decl.backend else "no backend declared"
        results = [CheckResult(decl.name, "backend", Status.TOOL_ERROR, detail=detail)]
    elif not (repo / decl.model).is_file():
        results = [CheckResult(decl.name, "model", Status.TOOL_ERROR, detail="model file missing")]
    else:
        try:
            spec = backend.extract_spec(repo / decl.model)
            results = list(backend.run_checks(spec, repo / decl.model))
        except Exception as e:  # noqa: BLE001 - a backend crash fails closed
            results = [CheckResult(decl.name, "backend", Status.TOOL_ERROR,
                                   detail=f"{type(e).__name__}")]
        if not results:
            results = [CheckResult(decl.name, "backend", Status.TOOL_ERROR, detail="no results")]
    for result in results:
        finding = result.finding()
        if finding is None:
            summary.passed += 1
            continue
        if finding.status is Status.TOOL_ERROR:
            summary.tool_errors += 1
        else:
            summary.failed += 1
        if decl.mode == "enforced":
            summary.findings.append(finding)


def conform(repo: Path, manifest_path: str, base: str | None, only: str | None,
            backends: BackendRegistry | None = None) -> RunOutcome:
    backends = BACKENDS if backends is None else backends
    path = repo / manifest_path
    if not path.is_file():
        raise UsageError(f"manifest not found: {manifest_path} (add a declarative conformance.toml "
                         "or pass --manifest FILE)")
    try:
        head = mf.loads(textio.decode_outside(reader.read_file(path)))
    except mf.ManifestError as e:
        raise UsageError(f"{manifest_path}: {e}") from None
    if only and head.protocol(only) is None:
        raise UsageError(f"--protocol {only}: not in {manifest_path}")

    base_manifest = None
    if base:
        if not _rev_exists(repo, base):
            raise UsageError(f"--base {base}: not a commit")
        text = _git_show(repo, base, manifest_path)
        if text is not None:
            try:
                base_manifest = mf.loads(text)
            except mf.ManifestError as e:
                raise UsageError(f"{manifest_path} at {base}: {e}") from None

    summary = RunSummary()
    for decl in head.protocols:
        if only and decl.name != only:
            continue
        _check_protocol(decl, repo, backends, summary)
    weakenings = [w for w in weaken.compare(base_manifest, head) if not only or w.protocol == only]
    summary.drift = len(weakenings)
    summary.bypass = sum(len(p.bypass_allowlist) for p in head.protocols)
    failed = bool(summary.findings or weakenings)
    log_lines = [
        f"manifest: {manifest_path}",
        f"protocols checked: {', '.join(summary.checked) or '-'}",
        f"protocols skipped: {', '.join(summary.skipped) or '-'}",
        f"pass {summary.passed} fail {summary.failed} tool_error {summary.tool_errors}",
        *(f.markdown() for f in summary.findings),
        *(w.markdown() for w in weakenings),
    ]
    return RunOutcome(summary, weakenings, Exit.FINDINGS if failed else Exit.OK, "\n".join(log_lines) + "\n")


def run_cli(repo: Path, manifest_path: str, base: str | None, only: str | None,
            fmt: str, out: Path | None, log: Path | None) -> Exit:
    start = time.perf_counter()
    outcome = conform(repo, manifest_path, base, only)
    text = render(outcome, fmt)
    if out is None:
        textio.Output.stdout(text)
    else:
        write_atomic(Path(out), textio.encode_outside(text))
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        textio.Output.write_file(log, outcome.log)
    traces.write_run_record(traces.run_record(outcome.summary, (time.perf_counter() - start) * 1000,
                                              int(outcome.exit)))
    return outcome.exit


def render(outcome: RunOutcome, fmt: str) -> str:
    """Failures only: findings and weakenings. A clean run prints nothing in Markdown
    and an empty failure list in JSON."""
    import json
    if fmt == "json":
        body = {
            "schema": "rco.conform.report/1",
            "ok": outcome.exit == Exit.OK,
            "failures": [f.to_dict() for f in outcome.summary.findings],
            "weakenings": [w.to_dict() for w in outcome.weakenings],
        }
        return json.dumps(body, separators=(",", ":"), sort_keys=True) + "\n"
    lines = [f.markdown() for f in outcome.summary.findings]
    lines += [w.markdown() for w in outcome.weakenings]
    return "".join(line + "\n" for line in lines)
