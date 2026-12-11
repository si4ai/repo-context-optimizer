"""Plans that overlap before any code exists (`rco merge-check --planned`, card 1229).

A card can carry a planned file list: the paths its work expects to touch. At
claim time the desk compares that list with

- the planned lists of other claimed cards (`--others`, a file the mill side
  fills from the cards' text), and
- the files each open branch changed (its merge-base with the target -> its head),

and prints a hint: which card or branch overlaps, on which files, in which
modules, and which modules depend on each other in the Forest of the target.

A hint only. It reads git and the two lists, runs no LLM, never writes, never
fails a claim (exit 0 whatever it finds; exit 2 is a usage error) and never
sets a merge order: `rco merge-check --order` does that for branches that
exist. The branch side reuses `diff.changed_paths` and the Forest of
`forest.build_forest`; the module of a path is the Layout of the target, so a
path that does not exist yet still has a module.

Planned list text (also the text of a card): one path per line, `#` starts a
comment; or, inside longer text, a `Planned files:` line followed by comma
separated paths on the line and `- path` lines under it, up to a blank line. A
path ending in `/` is a directory, one with `*`, `?` or `**` is a glob (the
repo's module glob rules); both are matched against the files of the target. A
plain path that is not in the target is a file the card plans to add.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from rco.ci import affected
from rco.core import diff, forest, gitread, modules, textio
from rco.core.output import Exit, UsageError, counted

SCHEMA = "rco.merge-check.planned/1"
SCHEMA_PLANS = "rco.plans/1"
# the hint's wording is Gardener's; it all lives here so one edit reaches every output
TITLE = "rco merge-check --planned  (hint only: never blocks a claim, never sets a merge order)"
LIMITS = (
    "a planned list is a guess: work that touches other files is not seen until it has commits",
    "an open branch is compared by the files it changed so far, not by what it will still change",
    "tests, docs and files that are not source count only as the same file, not by module",
    "a shared module or a module that depends on another is a nudge to talk, not a conflict",
    "no overlap listed is no proof the merged work fits: `rco merge-check` runs again on the PR",
)
MAX_EVENT_NAMES = 8
_HEADER = re.compile(r"^\s*planned[ _-]files\s*:\s*(.*)$", re.IGNORECASE)
_BULLET = re.compile(r"^\s*[-*]\s+(.*)$")


@dataclass(frozen=True, slots=True)
class Other:
    kind: str                    # "card" or "branch"
    name: str
    files: tuple[str, ...]       # its planned files (card) or changed files (branch)


@dataclass(frozen=True, slots=True)
class Hit:
    kind: str
    name: str
    files: tuple[str, ...]                          # planned on both sides
    modules: tuple[str, ...]                        # modules both sides touch
    you_depend: tuple[tuple[str, str], ...]         # (your module, their module it depends on)
    they_depend: tuple[tuple[str, str], ...]        # (their module, your module it depends on)


@dataclass(frozen=True, slots=True)
class PlannedReport:
    target: str
    card: str | None
    planned: tuple[str, ...]
    planned_modules: tuple[str, ...]
    cards: int
    branches: int
    hits: tuple[Hit, ...]
    notes: tuple[str, ...]

    def event_fields(self) -> dict:
        """What the events line records for this run: the counts and who was flagged."""
        return {"planned": len(self.planned), "compared": self.cards + self.branches,
                "flags": len(self.hits),
                "flagged": [f"{h.kind}:{h.name}"[:120] for h in self.hits[:MAX_EVENT_NAMES]]}

    def to_obj(self) -> dict:
        return {
            "schema": SCHEMA, "onto": self.target, "card": self.card,
            "planned": list(self.planned), "modules": list(self.planned_modules),
            "compared": {"cards": self.cards, "branches": self.branches},
            "flags": len(self.hits),
            "hits": [{"kind": h.kind, "name": h.name, "files": list(h.files),
                      "modules": list(h.modules),
                      "you_depend": [{"module": a, "on": b} for a, b in h.you_depend],
                      "they_depend": [{"module": a, "on": b} for a, b in h.they_depend]}
                     for h in self.hits],
            "notes": list(self.notes), "limits": list(LIMITS),
        }

    def to_markdown(self) -> str:
        who = f"card {self.card}" if self.card else "your plan"
        out = [f"# {TITLE}", "",
               f"{who}: {counted(len(self.planned), 'planned file')} in "
               f"{counted(len(self.planned_modules), 'module')}, compared with "
               f"{counted(self.cards, 'other card')} and "
               f"{self.branches} open {'branch' if self.branches == 1 else 'branches'} "
               f"(onto {self.target[:12]})."]
        out += [f"- {n}" for n in self.notes]
        if not self.hits:
            out += ["", "No overlap found."]
        for h in self.hits:
            out += ["", f"## {h.kind} {h.name}"]
            out += [f"- same file: `{f}`" for f in h.files]
            out += [f"- same module: `{m}`" for m in h.modules]
            out += [f"- your `{a}` depends on `{b}`, which they touch" for a, b in h.you_depend]
            out += [f"- their `{a}` depends on `{b}`, which you touch" for a, b in h.they_depend]
        out += ["", "## Cannot prove", ""] + [f"- {x}" for x in LIMITS]
        return "\n".join(out) + "\n"

    def exit_code(self) -> Exit:
        return Exit.OK   # a hint never blocks a claim


def parse_planned(text: str) -> tuple[str, ...]:
    """The planned entries in a list or in a card's text; see the module docstring."""
    lines = text.splitlines()
    if not any(_HEADER.match(ln) for ln in lines):
        return _entries(ln.split("#", 1)[0] for ln in lines)
    found: list[str] = []
    block = False
    for ln in lines:
        head = _HEADER.match(ln)
        if head:
            block = True
            found.append(head.group(1))
        elif block and not ln.strip():
            block = False
        elif block:
            bullet = _BULLET.match(ln)
            found.append(bullet.group(1) if bullet else ln)
    return _entries(found)


def _entries(chunks) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for chunk in chunks:
        for raw in re.split(r"[,\s]+", chunk.strip()):
            p = raw.strip("`'\"").replace("\\", "/")
            while p.startswith("./"):
                p = p[2:]
            if p:
                seen.setdefault(p)
    return tuple(sorted(seen))


def resolve(entries: Sequence[str], tree_paths: Sequence[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(files, notes): entries made into files of the target, plus files the card plans to add."""
    have = set(tree_paths)
    files: set[str] = set()
    notes: list[str] = []
    for e in entries:
        if any(c in e for c in "*?"):
            rx = modules.glob_regex(e)
            hit = {p for p in tree_paths if rx.match(p)}
        elif e in have:
            hit = {e}
        else:
            prefix = e if e.endswith("/") else e + "/"
            under = {p for p in tree_paths if p.startswith(prefix)}
            hit = under or (set() if e.endswith("/") else {e})   # a plain path not there: new file
        if not hit:
            notes.append(f"`{e}` matches no file at the target")
        files |= hit
    return tuple(sorted(files)), tuple(notes)


def _read(path: str) -> str:
    if path == "-":
        return textio.read_stdin()
    try:
        return textio.decode_outside(textio.read_outside(path))
    except OSError as e:
        raise UsageError(f"cannot read {path}: {e.strerror}") from None


def _cards(path: str, tree_paths: Sequence[str]) -> tuple[list[Other], list[str]]:
    """Other cards' planned lists from an `rco.plans/1` JSON file: cards with `card` and
    either `files` (a list) or `detail` (the card's text)."""
    try:
        obj = json.loads(_read(path))
    except ValueError:
        raise UsageError(f"--others {path} is not JSON") from None
    items = obj.get("cards") if isinstance(obj, dict) else obj
    if not isinstance(items, list) or any(not isinstance(i, dict) for i in items):
        raise UsageError(f"--others {path}: expected {{\"schema\": \"{SCHEMA_PLANS}\", \"cards\": [...]}}")
    out, notes = [], []
    for i in items:
        name = str(i.get("card", ""))
        if not name:
            raise UsageError(f"--others {path}: a card has no `card` name")
        files = i.get("files")
        entries = tuple(str(f) for f in files) if isinstance(files, list) else \
            parse_planned(str(i.get("detail", "")))
        got, note = resolve(entries, tree_paths)
        out.append(Other("card", name, got))
        notes += [f"card {name}: {n}" for n in note]
    return sorted(out, key=lambda o: o.name), notes


def _branch(repo: Path, target: str, name: str) -> Other:
    sha = gitread.resolve(repo, name)
    base = gitread.merge_base(repo, target, sha)
    return Other("branch", name, tuple(diff.changed_paths(gitread.ls_tree(repo, base),
                                                           gitread.ls_tree(repo, sha))))


def code_modules(files: Sequence[str], layout: modules.Layout) -> set[str]:
    """Modules of the source files only: tests, docs and the root files would make every plan
    share a module with every other and depend on all of them."""
    return {layout.module_of(f) for f in files if affected.is_code(f) and not affected.is_test(f)
            and not set(f.split("/")[:-1]) & affected._TEST_DATA_DIRS}


def compare(mine: Sequence[str], other: Other, layout: modules.Layout,
            deps: Mapping[str, Sequence[str]]) -> Hit | None:
    files = tuple(sorted(set(mine) & set(other.files)))
    mm, tm = code_modules(mine, layout), code_modules(other.files, layout)
    shared = tuple(sorted(mm & tm))
    you = tuple(sorted((a, b) for a in mm for b in deps.get(a, ()) if b in tm and b != a))
    they = tuple(sorted((a, b) for a in tm for b in deps.get(a, ()) if b in mm and b != a))
    if not (files or shared or you or they):
        return None
    return Hit(other.kind, other.name, files, shared, you, they)


def planned(repo: Path, branches: Sequence[str], planned_src: str | None, card: str | None,
            others_src: str | None, onto: str | None, order: bool = False,
            base: str | None = None, head: str | None = None) -> PlannedReport:
    """The hint for one planned list against other cards' lists and open branches."""
    if planned_src is None:
        raise UsageError("--card and --others need --planned")
    if order or base or head:
        raise UsageError("--planned takes no --order, --base or --head")
    target = gitread.resolve(repo, onto or gitread.default_branch(repo, gitread.ONTO_HINT))
    tree_paths = [e.path for e in gitread.ls_tree(repo, target)]
    mine, notes = resolve(parse_planned(_read(planned_src)), tree_paths)
    if not mine:
        raise UsageError("--planned names no file")
    cards, card_notes = _cards(others_src, tree_paths) if others_src else ([], [])
    others = [*cards, *sorted((_branch(repo, target, b) for b in dict.fromkeys(branches)),
                              key=lambda o: o.name)]
    layout = modules.layout_at(repo, target)
    deps = {e.id: e.depends_on for e in forest.build_forest(repo, target).entries}
    hits = tuple(h for o in others if (h := compare(mine, o, layout, deps)))
    return PlannedReport(target, card, mine, tuple(sorted(code_modules(mine, layout))),
                         len(cards), len(others) - len(cards), hits, (*notes, *card_notes))
