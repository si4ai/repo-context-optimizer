from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from rco import __version__
from rco.core import canon, gitread, textio
from rco.core.output import Exit, UsageError, timed
from rco.measure import baseline

from .inputs import SCHEMA, MODELED, assumptions
from .subjects import _candidates, _pick_commit, _pick_pair
from .commit_tasks import _t1, _t2, _t4
from .merge_tasks import _t3, _t5

@dataclass(frozen=True)
class TasksReport:
    obj: dict

    def to_obj(self) -> dict:
        return self.obj

    def exit_code(self) -> Exit:
        return Exit.OK

    def to_markdown(self) -> str:
        o = self.obj
        out = [f"# rco baseline --tasks  (HEAD={o['head'][:7]}, {o['tokenizer']})", "",
               f"**{MODELED}.**", "",
               "| task | side | steps | re-scans | printed | used | follow-up | task cost | "
               "density | correct |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---|"]
        for t in o["tasks"]:
            if "skipped" in t:
                out.append(f"| {t['id']} {t['name']} | skipped: {t['skipped']} | | | | | | | | |")
                continue
            for r in t["rows"]:
                out.append(f"| {t['id']} {t['name']} | {r['side']} | {r['steps']} | {r['rescans']} "
                           f"| {r['printed']} | {r['used']} | {r['follow_up']} | **{r['task_cost']}** "
                           f"| {r['density']} | {'yes' if r['correct'] else '**no**'} |")
        return "\n".join(out) + "\n"


def tasks(repo: Path, max_files: int, count: Callable[[str], int],
          tokenizer: str = "estimate chars/4") -> TasksReport:
    if max_files < 1:
        raise UsageError("--max-files must be at least 1")
    if not gitread.has_commit(repo):
        raise UsageError("no commits to measure")
    baseline._ctags_bin()  # the grep side needs it; fail before any task runs
    cands = _candidates(repo, max_files)
    subj = _pick_commit(cands)
    if subj is None:
        raise UsageError("no code commit with a parent to run the tasks on")
    pair = _pick_pair(repo)
    is_est = tokenizer.startswith("estimate")
    with timed("baseline --tasks"):
        done = [_t1(repo, subj, count), _t2(repo, subj, count), _t3(repo, pair, count),
                _t4(repo, cands, count), _t5(repo, pair, count)]
    done.sort(key=lambda t: t["id"])
    return TasksReport({
        "schema": SCHEMA,
        "rco_version": __version__,
        "head": gitread.resolve(repo, "HEAD"),
        "commit": subj.sha,
        "parent": subj.parent,
        "modeled": True,
        "tokenizer": "chars/4 (estimate)" if is_est else tokenizer,
        "tokenizer_is_estimate": is_est,
        "assumptions": assumptions(tokenizer, is_est),
        "tasks": done,
    })


def from_args(repo: Path, args, count: Callable[[str], int], tokenizer: str) -> TasksReport:
    """The `rco baseline --tasks` command: it takes only --max-files."""
    if args.grep or args.pr is not None or args.last is not None or args.since:
        raise UsageError("--tasks takes only --max-files, not --grep, --pr, --last or --since")
    return tasks(repo, args.max_files, count, tokenizer)
