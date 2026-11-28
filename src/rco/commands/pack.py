"""rco pack: the module map for an agent within a token budget."""
from __future__ import annotations

import argparse

from rco.commands.common import repo_of, resolve_sha, set_event, warn_unmatched_for
from rco.core.output import Exit, emit, note


def run(args: argparse.Namespace) -> Exit:
    from rco.core import pack
    repo = repo_of(args)
    sha = resolve_sha(repo, args.sha)
    warn_unmatched_for(repo, sha, args.for_paths)
    if sha is None:
        p = pack.empty_pack(args.budget)
    else:
        from rco.core.config import open_store
        store = open_store(repo, create=False)  # read only: pack never creates a store
        p = pack.pack(repo, sha, args.for_paths, args.budget, store)
    if p.used > p.budget:
        note(f"pack used ~{p.used} tokens, over the budget of {p.budget}")
    set_event(pack.event_fields(p))
    return emit(pack.PackReport(p, " ".join(args.for_paths or ())), args.format, args.out)
