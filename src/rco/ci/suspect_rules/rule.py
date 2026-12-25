from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

SIGNS: dict[int, str] = {
    1: "hidden-execution",
    2: "obfuscation",
    3: "install-hooks",
    4: "auth-backdoor",
    5: "trigger-condition",
    6: "network",
    7: "exfiltration",
    8: "process-file-abuse",
    9: "supply-chain",
    10: "weakened-check",
    11: "out-of-place",
}


CONF_ORDER: dict[str, int] = {"low": 0, "medium": 1, "high": 2}


TAG = "tag"


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    sign: int
    rx: re.Pattern[str]
    why: str
    conf: str
    paths: re.Pattern[str] | None = None  # the rule reads only paths that match (docs and locks too)
    tags: tuple[str, ...] = ()
    cap: str = ""            # the power a file has when this rule hits: net, proc, exec, secret, persist
    comments: bool = False   # also read comment lines
    docs: bool = False       # also read documentation files
    diff_only: bool = False  # only meaningful on the lines a change adds
    mask: bool = False       # hide quoted values in the snippet
    also: re.Pattern[str] | None = None  # a second regex the same line must match
    veto: Callable[[re.Match[str], str], bool] | None = None  # True drops the hit
    needs: re.Pattern[str] | None = None  # without this on the line the hit drops to low
    weak: re.Pattern[str] | None = None   # with this on the line the hit drops to low
    keep: bool = False       # a test file does not lower it (the rule is about test files)
    lit: tuple[str, ...] = ()  # lowercase strings, one of which every match contains (speed only)
    minline: int = 0          # only lines at least this long can match (speed only)
    nonascii: bool = False    # only a non-ASCII file can match (speed only)
    anchor: re.Pattern[str] | None = None  # a cheap pattern every match contains (speed only)
    row: str = ""      # the coverage-matrix row this rule serves (docs/design/suspects-coverage.md)
    level: str = ""    # the pattern level that reads it: text, structure or behavior
