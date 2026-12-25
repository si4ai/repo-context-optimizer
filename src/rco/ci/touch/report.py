from __future__ import annotations

from dataclasses import dataclass
from rco.ci import affected, nodes
from rco.core.output import Exit, UsageError, counted

from .model import SCHEMA_TOUCH, TouchResult

@dataclass(frozen=True)
class TouchReport:
    result: TouchResult
    as_list: bool = False

    def to_obj(self) -> dict:
        r = self.result
        return {
            "schema": SCHEMA_TOUCH,
            "sha": r.sha,
            "queries": list(r.queries),
            "matched": [m.to_obj() for m in r.matched],
            "unmatched": list(r.unmatched),
            "ambiguous": [a.to_obj() for a in r.ambiguous],
            "seed_files": list(r.seed_files),
            "callers": [c.to_obj() for c in r.callers],
            "files": list(r.files),
            "tests": list(r.tests),
            "all_tests": list(r.all_tests),
            "nodes": list(r.nodes),
            "whole": dict(r.whole),
            "run_all": r.run_all,
            "reasons": list(r.reasons),
            "why": dict(r.why),
            "cautious": r.cautious,
        }

    def to_markdown(self) -> str:
        r = self.result
        if self.as_list:
            return "".join(f"{n}\n" for n in r.nodes) or "\n"
        out = [f"# rco touch {r.sha[:12]}", ""]
        out += [f"## Found ({len(r.matched)})", ""]
        out += [f"- `{m.defn.file}:{m.defn.symbol}` ({m.defn.kind})" for m in r.matched] or ["- none"]
        if r.unmatched:
            out += ["", f"## Missing ({len(r.unmatched)})", ""]
            out += [f"- `{u}`" for u in r.unmatched]
        if r.ambiguous:
            out += ["", f"## Over-matched ({len(r.ambiguous)})", ""]
            for a in r.ambiguous:
                cands = ", ".join(f"`{c.file}:{c.symbol}`" for c in a.candidates)
                out.append(f"- `{a.query}`: {cands}")
        out += ["", f"## Called by ({len(r.callers)})", ""]
        out += [c.to_markdown() for c in r.callers] or ["- none"]
        out += ["", f"## Files ({len(r.files)})", ""]
        out += [f"- `{f}`" for f in r.files] or ["- none"]
        if r.run_all:
            out += ["", "**Run all tests.**", ""]
            out += [f"- {x}" for x in r.reasons]
        out += ["", f"## Tests ({len(r.tests)})", ""]
        out += [f"- `{t}`" for t in r.tests] or ["- none"]
        if not r.run_all:
            out += ["", f"## Test nodes ({len(r.nodes)})", ""]
            out += [f"- `{n}`" for n in r.nodes] or ["- none"]
            if r.whole:
                out += ["", f"## Whole file ({len(r.whole)})", ""]
                out += [f"- `{p}`: {w}" for p, w in r.whole]
        return "\n".join(out) + "\n"

    def exit_code(self) -> Exit:
        if self.result.unmatched or self.result.ambiguous:
            return Exit.FINDINGS
        return Exit.OK
