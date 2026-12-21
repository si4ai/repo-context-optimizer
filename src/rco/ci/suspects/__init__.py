"""rco suspects: code worth a second look (card 1466).

It lists lines a reviewer should read twice: hidden execution, obfuscation,
install hooks, auth backdoors, trigger conditions, network surprises,
exfiltration, process and file abuse, supply-chain weak spots, weakened
checks and out-of-place power (the 11 signs in rco.ci.suspect_rules.SIGNS).
Each finding is path:line, a sign, a confidence and the reason, from git
objects only (never the working tree) and with no network.

It gives candidates, not a verdict. A clean report does not mean the code
is safe: it cannot see a well-hidden backdoor, a malicious dependency
whose code is not in the repository, or an intent that no line shows.

  rco suspects [REV]                   every file at REV (default HEAD)
  rco suspects --diff [BASE [HEAD]]    only what a change adds, plus the
                                       checks only a change can show (a check
                                       removed, a file that gained a power,
                                       a file outside --scope)
  --staged / --worktree                the index or the working tree is HEAD

Rules and confidence: rco.ci.suspect_rules. The checks that need two
versions of a file: rco.ci.suspect_diff.
"""
from __future__ import annotations

from rco.ci.suspects.deps import (
    _ACTION,
    _FROM,
    _INTERPRETER_KEY,
    _NPM_DEP,
    _REQ,
    _SHA40,
    _TOML_ENTRY,
    _URL_DEP,
    _action_hits,
    _cargo_hits,
    _dep,
    _from_hits,
    _gem_hits,
    _npm_hits,
    _one_edit,
    _req_hits,
    _squat,
    _toml_hits,
    dep_hits,
)
from rco.ci.suspects.report import (
    Finding,
    Hit,
    MAX_BYTES,
    MAX_SCAN_CHARS,
    MAX_SNIPPET,
    MINIFIED_LINE,
    NOTE,
    SCHEMA,
    SuspectsReport,
    _CODE_MARKS,
    _COMMENT,
    _code_marks,
    _is_code,
    _snippet,
)
from rco.ci.suspects.runner import (
    SuspectDiffReader,
    SuspectReader,
    _demote,
    _glob_re,
    _head,
    _hit_obj,
    findings_of,
    hit_of,
    matches,
    readable,
    scan_tree,
    suspects,
    text_of,
)
from rco.ci.suspects.scanner import (
    _ARCHIVE_TOP,
    _COMBOS,
    _CONCAT_HINT,
    _FILE_RX,
    _LITERALS,
    _MATCHER_CACHE,
    _applicable,
    _behavior_hits_with_caps,
    _candidates,
    _file_rx,
    _lit_lines,
    _lit_matcher,
    _long_lines,
    _own_name_hit,
    _rx_lines,
    _scan_literals,
    _scan_text_with_caps,
    _spaced,
    _trie_regex,
    _units,
    archive_name_hits,
    combos,
    literals,
    scan_text,
    structure_hits,
    text_hits,
)

__all__ = [
    "Finding",
    "Hit",
    "MAX_BYTES",
    "MAX_SCAN_CHARS",
    "MAX_SNIPPET",
    "MINIFIED_LINE",
    "NOTE",
    "SCHEMA",
    "SuspectDiffReader",
    "SuspectReader",
    "SuspectsReport",
    "archive_name_hits",
    "combos",
    "dep_hits",
    "findings_of",
    "hit_of",
    "literals",
    "matches",
    "readable",
    "scan_text",
    "scan_tree",
    "structure_hits",
    "suspects",
    "text_hits",
    "text_of",
]
