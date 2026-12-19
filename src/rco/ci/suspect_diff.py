"""The checks of `rco suspects --diff` that need a change, not one tree (card 1466).

A change shows what a tree cannot: a check that was removed, a file that
gained a power it never had, a vendored file that moved, a lock file that
changed alone, a file outside the scope the author stated. Everything else
is the same line scan as the tree mode, kept to the lines the change adds
and to text the base did not already have.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from rco.ci import suspect_rules as R
from rco.ci.suspects import (Finding, Hit, findings_of, matches, readable, scan_text, text_of)
from rco.core import diff as core_diff, gitread

_AUTH = re.compile(
    r"(?i)@login_required|@permission_required|@requires_auth|@authenticated|@PreAuthorize|@Secured|"
    r"@RolesAllowed|\[Authorize|\bis_authenticated|\bhas_perm|\bcheck_permission|\bcheck_auth|"
    r"\bverify_(?:token|signature|jwt)|\bjwt\.decode|\bauthorize\(|\brequire_auth|\bpermission_classes|"
    r"\bhmac\.compare_digest|\bcheckAuth|\bensureAuthenticated|\bisAuthenticated|\bverifyToken|\bauthenticate\w*\(")
_GATE = re.compile(r"(?i)^\s*-?\s*[\w-]+\s*:.*\b(?:test|pytest|lint|check|verify|audit|scan|gate|required|needs)\b")
_CI_FILE = re.compile(R.WORKFLOW.pattern + r"|(?:^|/)(?:tox\.ini|\.pre-commit-config\.yaml)$")
_COMMENTISH = re.compile(r"^\s*(?:#|//|/\*|\*|--\s)")
POWERS = ("net", "proc", "exec", "secret", "persist", "spy", "destruct")
_POWER_WORD = {
    "net": "network", "proc": "process", "exec": "dynamic execution", "secret": "secret-reading",
    "persist": "persistence", "spy": "capture", "destruct": "destructive",
}


def _new_enough(hits: list[Hit], added: set[int], base_hits: list[Hit]) -> list[Hit]:
    """Hits on added lines, less text the base already had (a move or a reformat is not new)."""
    key = lambda h: (h.rule, h.text)  # noqa: E731
    head_n, base_n = Counter(key(h) for h in hits), Counter(key(h) for h in base_hits)
    surplus = {k: head_n[k] - base_n.get(k, 0) for k in head_n}
    kept: list[Hit] = []
    for h in hits:
        if h.line not in added and not any(n in added for n in h.near):
            continue
        if surplus[key(h)] > 0:
            surplus[key(h)] -= 1
            kept.append(h)
    return kept


def _removed_checks(path: str, removed: tuple[tuple[int, str], ...], added: set[int],
                    head_auth: list[int], head_gate: list[int]) -> list[Finding]:
    """head_auth, head_gate: the head lines that carry an auth or CI gate check (not comments)."""
    out: list[Finding] = []
    for rx, rule, why, only, head_lines in (
            (_AUTH, "auth-removed", "an authentication or permission check was removed", None, head_auth),
            (_GATE, "gate-removed", "a test, check or gate step was removed from a CI file", _CI_FILE, head_gate)):
        if only is not None and not only.search(path):
            continue
        gone = [(n, t) for n, t in removed if rx.search(t) and not _COMMENTISH.match(t)]
        back = sum(1 for n in head_lines if n in added)
        for n, t in gone[:max(0, len(gone) - back)]:
            out.append(Finding(path, n, 10, rule, "medium", f"{why} (line {n} of the base)", " ".join(t.split())[:110]))
    return out


def _gained(path: str, base_hits: list[Hit], kept: list[Hit], head_hits: list[Hit]) -> list[Finding]:
    old = {h.cap for h in base_hits if h.cap}
    out: list[Finding] = []
    for cap in POWERS:
        new = [h for h in kept if h.cap == cap]
        if cap in old or not new or not any(h.cap == cap for h in head_hits):
            continue
        conf = "medium" if R.DECLARATIVE_ROLE.search(path) else "low"
        out.append(Finding(path, new[0].line, 11, "power-gained", conf,
                           f"a file with no {_POWER_WORD[cap]} power before now has it", new[0].text))
    return out


def _lock_findings(changed: set[str]) -> list[Finding]:
    out: list[Finding] = []
    for p in sorted(changed):
        name = p.rsplit("/", 1)[-1]
        manifests = R.LOCK_MANIFEST.get(name)
        if manifests:
            folder = p[: len(p) - len(name)]
            if not any(folder + m in changed for m in manifests):
                out.append(Finding(p, 1, 9, "lock-alone", "medium",
                                   "a lock file changed and its manifest did not", name))
    return out


def scan_change(repo: Path, base: str, head: str, skip: list[re.Pattern[str]],
                scope: list[re.Pattern[str]]) -> tuple[list[Finding], int, int]:
    """(findings, files read, files skipped) for the change from base to head."""
    be, he = gitread.ls_tree(repo, base), gitread.ls_tree(repo, head)
    old = {e.path: e for e in readable(be)}
    new = {e.path: e for e in readable(he)}
    paths = [p for p in core_diff.changed_paths(be, he) if not matches(p, skip) and (p in old or p in new)]
    from rco.ci.suspects import SuspectDiffReader, hit_of
    from rco.core.sources import Sources
    old_src = Sources(repo, old.values())
    new_src = Sources(repo, new.values())
    reader = new_src.reader.like(SuspectDiffReader)
    heads = reader.get(new_src, [p for p in paths if p in new])
    bases = reader.like(SuspectDiffReader).get(old_src, [p for p in paths if p in old])
    lines = gitread.diff_lines(repo, base, head)
    out: list[Finding] = []
    scanned = skipped = 0
    for p in paths:
        added_nums, removed = lines.get(p, ((), ()))
        added = set(added_nums)
        head_side = heads[p] if p in new else None
        base_side = bases[p] if p in old else None
        head_text = head_side is not None and head_side["text"]
        base_text = base_side is not None and base_side["text"]
        if p in new and not head_text:
            skipped += 1
        if head_text:
            scanned += 1
            hits = [hit_of(h) for h in head_side["hits"]]
            base_hits = [hit_of(h) for h in base_side["hits"]] if base_text else []
            kept = _new_enough(hits, added, base_hits)
            out += findings_of(p, kept)
            if base_text and not R.TESTY_PATH.search(p) and not R.DOC_PATH.search(p):
                out += _gained(p, base_hits, kept, hits)
            out += _removed_checks(p, removed, added, head_side["auth"], head_side["gate"])
        elif p not in new and R.TESTY_PATH.search(p):
            out.append(Finding(p, 1, 10, "test-deleted", "low", "a test file was deleted", p.rsplit("/", 1)[-1]))
        if R.VENDOR_DIR.search(p):
            out.append(Finding(p, 1, 9, "vendored-changed", "medium",
                               "vendored code changed; compare it with its upstream", p.rsplit("/", 1)[-1]))
        if scope and not matches(p, scope):
            out.append(Finding(p, 1, 11, "outside-scope", "medium",
                               "the change touches a file outside the stated scope", p.rsplit("/", 1)[-1]))
    return out + _lock_findings(set(paths)), scanned, skipped
