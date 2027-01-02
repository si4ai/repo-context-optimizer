"""One conform run: load the manifest, compare it with the base, ask backends.

tiers: the pr tier (default) runs only the protocols a change since --base touched
(declared files, model includes, dependencies, SQL state stores, and any changed
non-doc source file that writes to a declared state store) and reuses cached
verifier results keyed by (model hash, verifier version, flags). The release
tier runs every protocol and ignores the cache. Both tiers search exhaustively; a
search that is not exhaustive is a tool_error.
"""
from __future__ import annotations

import dataclasses
import time
from dataclasses import dataclass
from pathlib import Path

from rco.conform import manifest as mf, traces, weaken
from rco.conform import cache as cache_mod
from rco.conform.adapters import BACKENDS, BackendRegistry
from rco.conform.spin import SpinAdapter
from rco.conform.tla import TlaAdapter
from rco.conform.spec_table import SpecTableAdapter
from rco.conform import advisory, bypass, contracts, mapping, replay
from rco.conform.spec import ProtocolSpec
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


def _check_code(decl: mf.ProtocolDecl, repo: Path, summary: RunSummary, notes: list[str],
               files: list[str] | None, classifier_mode: str | None = None) -> None:
    """static code checks: anchors, mapping, fingerprint, pairing and bypass writes."""
    if not (decl.code or decl.state_stores or decl.spec.transitions):
        return
    try:
        findings, _ = mapping.check_code(repo, decl)
        found_bypass = bypass.check_bypass(repo, decl, files)
    except Exception as e:  # noqa: BLE001 - a checker crash fails closed
        findings, found_bypass = [Finding(decl.name, "code", "static", "static checks run",
                                          type(e).__name__, Status.TOOL_ERROR)], []
    for f in findings:
        if f.where == "fingerprint":
            summary.drift += 1
        if f.status is Status.TOOL_ERROR:
            summary.tool_errors += 1
        else:
            summary.failed += 1
    summary.bypass += sum(1 for f in found_bypass if f.where == "bypass")
    for f in [*findings, *found_bypass]:
        if f in found_bypass:
            summary.failed += 1
        if decl.mode == "enforced":
            summary.findings.append(f)
        else:
            notes.append("shadow " + f.markdown()[2:])
    # Optional shadow-only advisory plugin: strictly non-blocking and fail-open.
    adv_items = advisory.run_shadow(repo, decl, found_bypass, mode=classifier_mode)
    for item in adv_items:
        notes.append(f"advisory {decl.name}: {item.kind} {item.where} ({item.verdict}, {item.score:.2f})")


def _check_protocol(decl: mf.ProtocolDecl, repo: Path, backends: BackendRegistry,
                    summary: RunSummary, notes: list[str]) -> ProtocolSpec | None:
    if decl.mode == "legacy":
        summary.skipped.append(decl.name)
        return None
    summary.checked.append(decl.name)
    backend = backends.get(decl.backend) if decl.backend else None
    results: list[CheckResult]
    extracted_spec: ProtocolSpec | None = None
    if backend is None:
        detail = f"no backend {decl.backend!r}" if decl.backend else "no backend declared"
        results = [CheckResult(decl.name, "backend", Status.TOOL_ERROR, detail=detail)]
    elif not (repo / decl.model).is_file():
        results = [CheckResult(decl.name, "model", Status.TOOL_ERROR, detail="model file missing")]
    else:
        try:
            spec = backend.extract_spec(repo / decl.model)
            # the manifest's checks (id, expectation, kind, ltl, runtime/compiler options)
            spec = dataclasses.replace(spec, name=decl.name,
                                       checks=decl.spec.checks or spec.checks)
            extracted_spec = spec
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
        else:
            suffix = f" [{result.detail}]" if result.detail else ""
            notes.append("shadow " + finding.markdown()[2:] + suffix)
    return extracted_spec


def _merged_spec(decl: mf.ProtocolDecl, extracted: ProtocolSpec | None) -> ProtocolSpec:
    if extracted is None:
        return decl.spec
    return ProtocolSpec(
        name=decl.name,
        states=decl.spec.states or extracted.states,
        transitions=decl.spec.transitions or extracted.transitions,
        invariants=decl.spec.invariants or extracted.invariants,
        checks=decl.spec.checks or extracted.checks,
    )


def _check_traces(decl: mf.ProtocolDecl, spec: ProtocolSpec, repo: Path,
                  summary: RunSummary, notes: list[str]) -> None:
    if not decl.traces:
        return
    res = replay.replay_files(
        spec,
        [repo / p for p in decl.traces],
        initial_states=decl.initial_states or None,
        min_coverage=decl.min_edge_coverage,
    )
    notes.append(
        f"{decl.name}: trace replay {res.events} events, "
        f"edge coverage {res.coverage_pct:.2f}% ({len(res.covered_edges)}/{len(res.model_edges)})"
    )
    for f in res.findings:
        if f.status is Status.TOOL_ERROR:
            summary.tool_errors += 1
        else:
            summary.failed += 1
        if decl.mode == "enforced":
            summary.findings.append(f)
        else:
            notes.append("shadow " + f.markdown()[2:])
    if res.ok:
        summary.passed += 1


def _check_contracts(head: mf.Manifest, decl: mf.ProtocolDecl, spec: ProtocolSpec,
                     repo: Path, summary: RunSummary, notes: list[str]) -> None:
    for cdecl in head.contracts:
        if cdecl.protocol != decl.name:
            continue
        cpath = repo / cdecl.spec
        if not cpath.is_file():
            findings = [Finding(decl.name, "contract", cdecl.name,
                                f"contract file {cdecl.spec}", "missing", Status.TOOL_ERROR)]
        else:
            try:
                cspec = contracts.load_contract(cpath)
                findings = contracts.verify_contract(spec, cspec, role=cdecl.role,
                                                     expected_version=cdecl.version)
            except contracts.ContractError as exc:
                findings = [Finding(decl.name, "contract", cdecl.name,
                                    "valid contract spec", str(exc), Status.TOOL_ERROR)]
        if not findings:
            summary.passed += 1
            notes.append(f"{decl.name}: contract {cdecl.name} v{cdecl.version} ({cdecl.role}) ok")
            continue
        for f in findings:
            if f.status is Status.TOOL_ERROR:
                summary.tool_errors += 1
            else:
                summary.failed += 1
            if decl.mode == "enforced":
                summary.findings.append(f)
            else:
                notes.append("shadow " + f.markdown()[2:])


TIERS = ("pr", "release")


def default_backends(repo: Path, tier: str = "pr") -> BackendRegistry:
    """the built-in backends: spin (with the tier's cache policy) and tlc."""
    registry = BackendRegistry()
    cache = cache_mod.ResultCache(cache_mod.cache_dir(repo), enabled=(tier != "release"))
    registry.register("spin", SpinAdapter(tier=tier, cache=cache))
    registry.register("tlc", TlaAdapter(tier=tier))
    registry.register("tla", TlaAdapter(tier=tier))
    table = SpecTableAdapter()
    registry.register("spec_table", table)
    registry.register("table", table)
    registry.register("spectable", table)
    return registry


def changed_since(repo: Path, base: str) -> set[str] | None:
    """paths changed between the merge base of base and the working tree, or None when unknown."""
    done = textio.run_outside(["git", "-C", str(repo), "merge-base", base, "HEAD"])
    start = textio.decode_outside(done.stdout).strip() if done.returncode == 0 else base
    done = textio.run_outside(["git", "-C", str(repo), "diff", "--name-only", "-z", start])
    if done.returncode != 0:
        return None
    names = {n for n in textio.decode_outside(done.stdout).split("\0") if n}
    extra = textio.run_outside(["git", "-C", str(repo), "ls-files", "-z", "--others", "--exclude-standard"])
    if extra.returncode == 0:
        names |= {n for n in textio.decode_outside(extra.stdout).split("\0") if n}
    return names


def touched_protocols(repo: Path, head: mf.Manifest, manifest_path: str, changed: set[str]) -> set[str] | None:
    """protocols whose watched files changed, or whose declared state stores are written by a
    changed non-doc source file; None when the analysis is uncertain (run all)."""
    from rco.conform import check_ci
    derived = check_ci.derive(repo, head, manifest_path)
    if derived.uncertain:
        return None
    touched = {name for name, files in derived.watched.items() if files & changed}
    scannable = [rel for rel in sorted(changed) if not bypass.is_skipped(rel)]
    if scannable:
        for decl in head.protocols:
            if decl.mode == "legacy" or decl.name in touched or not decl.state_stores:
                continue
            for rel in scannable:
                if bypass.writes_in(repo, rel, decl.state_stores):
                    touched.add(decl.name)
                    break
    return touched


def conform(repo: Path, manifest_path: str, base: str | None, only: str | None,
            backends: BackendRegistry | None = None, tier: str = "pr",
            classifier_mode: str | None = None) -> RunOutcome:
    if backends is None:
        backends = BACKENDS if BACKENDS.names() else default_backends(repo, tier)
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

    touched: set[str] | None = None
    if base and tier == "pr" and not only:
        changed = changed_since(repo, base)
        if changed is not None:
            touched = touched_protocols(repo, head, manifest_path, changed)
    summary = RunSummary()
    notes: list[str] = []
    files: list[str] | None = None
    for decl in head.protocols:
        if only and decl.name != only:
            continue
        if touched is not None and decl.name not in touched and decl.mode != "legacy":
            summary.skipped.append(decl.name)
            notes.append(f"{decl.name}: skipped, unchanged since {base} (pr tier)")
            continue
        backend = backends.get(decl.backend) if decl.backend else None
        if isinstance(backend, SpinAdapter):
            backend.defines = decl.defines
            backend.cc_defines = decl.cc_defines
            backend.memory_gib = decl.memory_gib
            backend.last_capability = None
        extracted = _check_protocol(decl, repo, backends, summary, notes)
        if decl.mode != "legacy":
            merged = _merged_spec(decl, extracted)
            if files is None and decl.state_stores:
                files = bypass.repo_files(repo)
            _check_code(decl, repo, summary, notes, files, classifier_mode=classifier_mode)
            _check_traces(decl, merged, repo, summary, notes)
            _check_contracts(head, decl, merged, repo, summary, notes)
        if isinstance(backend, SpinAdapter):
            cap = backend.capabilities()
            notes.append(f"{decl.name}: spin {cap.verifier_version or '?'} flags {' '.join(cap.flags)} "
                         f"depth {cap.search_depth} exhaustive {cap.exhaustive} "
                         f"runs {backend.runs} cached {backend.hits}")
        elif isinstance(backend, TlaAdapter):
            cap = backend.capabilities()
            notes.append(f"{decl.name}: tlc {cap.verifier_version or '?'} flags {' '.join(cap.flags)} "
                         f"exhaustive {cap.exhaustive} runs {backend.runs}")
        if decl.code and decl.mode != "legacy":
            notes.append(f"{decl.name}: code fingerprint {mapping.code_fingerprint(repo, decl) or '-'}")
    weakenings = [w for w in weaken.compare(base_manifest, head) if not only or w.protocol == only]
    summary.drift = len(weakenings)
    summary.bypass += sum(len(p.bypass_allowlist) for p in head.protocols)
    failed = bool(summary.findings or weakenings)
    log_lines = [
        f"manifest: {manifest_path}",
        f"protocols checked: {', '.join(summary.checked) or '-'}",
        f"protocols skipped: {', '.join(summary.skipped) or '-'}",
        f"tier: {tier}",
        f"pass {summary.passed} fail {summary.failed} tool_error {summary.tool_errors}",
        *notes,
        *(f.markdown() for f in summary.findings),
        *(w.markdown() for w in weakenings),
    ]
    return RunOutcome(summary, weakenings, Exit.FINDINGS if failed else Exit.OK, "\n".join(log_lines) + "\n")


def run_cli(repo: Path, manifest_path: str, base: str | None, only: str | None,
            fmt: str, out: Path | None, log: Path | None, tier: str = "pr",
            classifier_mode: str | None = None) -> Exit:
    start = time.perf_counter()
    outcome = conform(repo, manifest_path, base, only, tier=tier, classifier_mode=classifier_mode)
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
