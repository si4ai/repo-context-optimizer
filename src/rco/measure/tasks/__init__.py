"""`rco baseline --tasks`: tokens to finish five fixed tasks, rco against grep or git (card 1418).

A MODELED agent, not a live agent run. For each task both sides get the same job
and one truth answer taken from git or ctags, not from rco. Per side the report
carries the steps, the re-scans, the tokens printed, the tokens used, the follow-up
file slice, the task cost, the density (used / cost) and whether the answer is
correct. rco is charged only for the JSON fields the task reads (modeled: which
fields a task reads is a judgement fixed in this file); grep and git are charged
for their full stdout, because a shell agent reads it top to bottom. Tokens come
from one tokenizer for both sides, named in the output.

Tasks run on the newest code commit that also changes a test file (else the newest
code commit): T1 find a definition and open it, T2 which tests to run, T4 contract
changes of the commit; and on the newest two diverged branch tips of merge commits:
T3 can one merge onto the other, T5 merge order of the pair. A task whose input the
history lacks is reported as skipped with the reason, never as a pass.
"""

from __future__ import annotations

from .inputs import (
    SCHEMA,
    MODELED,
    DEF_KINDS,
    _DEF_WORD,
    _SKIP_NAMES,
    assumptions,
    _run,
    _git,
    _rco,
    _cj,
    _blob,
    Tag,
    _tags,
    _row,
    _slice,
    _grep_block_end,
)
from .subjects import Subject, _candidates, _pick_commit, _pick_pair
from .commit_tasks import _t1, _t2, _defs, _t4
from .merge_tasks import _mt, _t3, _t5
from .report import TasksReport, tasks, from_args

__all__ = [
    "SCHEMA",
    "MODELED",
    "DEF_KINDS",
    "_DEF_WORD",
    "_SKIP_NAMES",
    "assumptions",
    "_run",
    "_git",
    "_rco",
    "_cj",
    "_blob",
    "Tag",
    "_tags",
    "_row",
    "_slice",
    "_grep_block_end",
    "Subject",
    "_candidates",
    "_pick_commit",
    "_pick_pair",
    "_t1",
    "_t2",
    "_defs",
    "_t4",
    "_mt",
    "_t3",
    "_t5",
    "TasksReport",
    "tasks",
    "from_args",
]
