"""Report types and file-creation helper for rco init."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from rco.core import textio
from rco.core.output import Exit, write_atomic

SCHEMA_INIT = "rco.init/1"


@dataclass(frozen=True, slots=True)
class Step:
    path: str
    action: str  # "wrote", "kept", "removed", "absent", "added", "updated"
    detail: str = ""


@dataclass(frozen=True)
class InitReport:
    steps: tuple[Step, ...]
    agents_tokens: int | None = None
    agents_tokenizer: str | None = None

    def to_obj(self) -> dict:
        obj: dict = {"schema": SCHEMA_INIT,
                     "steps": [{"path": s.path, "action": s.action, "detail": s.detail}
                               for s in self.steps]}
        if self.agents_tokens is not None:
            obj["agents_tokens"] = self.agents_tokens
            obj["agents_tokenizer"] = self.agents_tokenizer
        return obj

    def to_markdown(self) -> str:
        out = ["# rco init", ""]
        out += [f"- {s.action} `{s.path}`" + (f": {s.detail}" if s.detail else "")
                for s in self.steps]
        if self.agents_tokens is not None:
            out += ["", f"agents block: {self.agents_tokens} tokens ({self.agents_tokenizer})"]
        return "\n".join(out) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK


def _write_new(top: Path, rel: str, text: str, mode: int | None = None) -> Step:
    p = top / rel
    if p.exists():
        return Step(rel, "kept", "exists; not overwritten")
    p.parent.mkdir(parents=True, exist_ok=True)
    textio.Output.write_file(p, text)
    if mode is not None:
        os.chmod(p, mode)
    return Step(rel, "wrote")
