from __future__ import annotations

from dataclasses import replace as _replace  # noqa: E402

from .table import RULES

LEVELS = ("text", "structure", "behavior")


COVERAGE: dict[str, tuple[str, str]] = {
    # hidden execution
    "dyn-eval": ("import-time payloads", "structure"),
    "ruby-eval": ("import-time payloads", "structure"),
    "eval-callback": ("import-time payloads", "structure"),
    "lit-eval": ("import-time payloads", "structure"),
    "new-function": ("import-time payloads", "structure"),
    "vm-run": ("import-time payloads", "structure"),
    "deserialize": ("import-time payloads", "structure"),
    "reflect-process": ("import-time payloads", "structure"),
    "dyn-import": ("import-time payloads", "structure"),
    "globals-lookup": ("import-time payloads", "structure"),
    "builtin-lookup": ("import-time payloads", "structure"),
    "php-eval-input": ("backdoors and time bombs", "structure"),
    "php-create-function": ("import-time payloads", "structure"),
    "ps-iex": ("download-and-execute", "structure"),
    "shell-eval": ("import-time payloads", "structure"),
    "sql-dyn": ("own-code and workflow vulnerabilities", "structure"),
    "cobol-system": ("import-time payloads", "structure"),
    "decode-tag": ("obfuscation", "structure"),
    "decode-run-line": ("obfuscation", "structure"),
    # obfuscation
    "packed-js": ("obfuscation", "text"),
    "obfuscator-names": ("obfuscation", "text"),
    "escape-run": ("obfuscation", "text"),
    "chr-chain": ("obfuscation", "text"),
    "jsfuck": ("obfuscation", "text"),
    "homoglyph": ("obfuscation", "text"),
    "long-base64": ("obfuscation", "text"),
    "long-hex": ("obfuscation", "text"),
    "bidi-control": ("obfuscation", "text"),
    "zero-width": ("obfuscation", "text"),
    "high-entropy": ("obfuscation", "text"),
    "rebuilt-concat": ("obfuscation", "text"),
    "rot13-text": ("obfuscation", "text"),
    # install and build hooks
    "fetch-pipe-shell": ("download-and-execute", "text"),
    "setup-run": ("install hooks", "structure"),
    "pth-import": ("install hooks", "structure"),
    "startup-module": ("install hooks", "structure"),
    "npm-lifecycle-risky": ("install hooks", "structure"),
    "npm-lifecycle": ("install hooks", "structure"),
    "composer-hook": ("install hooks", "structure"),
    "build-backend-path": ("install hooks", "structure"),
    "build-rs-spawn": ("install hooks", "structure"),
    "go-generate-fetch": ("install hooks", "structure"),
    "cmake-fetch": ("install hooks", "structure"),
    "terraform-provisioner": ("install hooks", "structure"),
    "workflow-target": ("malicious workflow steps or PRs", "structure"),
    "workflow-inject": ("own-code and workflow vulnerabilities", "structure"),
    # auth backdoors
    "cred-literal": ("leaked secrets", "text"),
    "token-shape": ("leaked secrets", "text"),
    "credential-compare": ("backdoors and time bombs", "structure"),
    "token-compare": ("backdoors and time bombs", "structure"),
    "magic-user": ("backdoors and time bombs", "structure"),
    "request-secret-compare": ("backdoors and time bombs", "structure"),
    "auth-off-name": ("backdoors and time bombs", "structure"),
    "auth-hard-true": ("backdoors and time bombs", "structure"),
    # trigger conditions
    "gate-date-epoch": ("backdoors and time bombs", "structure"),
    "gate-date-now": ("backdoors and time bombs", "structure"),
    "gate-host": ("backdoors and time bombs", "structure"),
    "gate-user": ("backdoors and time bombs", "structure"),
    "gate-env": ("backdoors and time bombs", "structure"),
    "gate-weekday": ("backdoors and time bombs", "structure"),
    "gate-random": ("backdoors and time bombs", "structure"),
    "gate-counter": ("backdoors and time bombs", "structure"),
    # network
    "raw-listener": ("backdoors and time bombs", "behavior"),
    "http-listener": ("backdoors and time bombs", "behavior"),
    "hard-ip": ("backdoors and time bombs", "text"),
    "reverse-shell": ("backdoors and time bombs", "behavior"),
    "exfil-endpoint": ("env and credential exfiltration", "text"),
    "miner-pool": ("miners", "text"),
    "miner-client": ("miners", "text"),
    "miner-algo-pool": ("miners", "text"),
    "dns-subshell": ("env and credential exfiltration", "behavior"),
    "dns-built-name": ("env and credential exfiltration", "behavior"),
    # exfiltration
    "secret-read": ("env and credential exfiltration", "behavior"),
    "send-tag": ("env and credential exfiltration", "behavior"),
    "download-tag": ("download-and-execute", "behavior"),
    # process and file abuse
    "shell-spawn": ("download-and-execute", "structure"),
    "shell-interp": ("download-and-execute", "structure"),
    "ps-flags": ("download-and-execute", "structure"),
    "ps-encoded": ("obfuscation", "text"),
    "chmod-wide": ("persistence", "structure"),
    "chmod-x-tag": ("download-and-execute", "structure"),
    "startup-write": ("persistence", "structure"),
    "path-hijack": ("persistence", "structure"),
    # weakened checks
    "tls-off": ("own-code and workflow vulnerabilities", "structure"),
    "auth-open": ("own-code and workflow vulnerabilities", "structure"),
    "test-skip": ("own-code and workflow vulnerabilities", "structure"),
    "ci-loosen": ("malicious workflow steps or PRs", "structure"),
    "workflow-write-perm": ("malicious workflow steps or PRs", "structure"),
    "debug-on": ("own-code and workflow vulnerabilities", "structure"),
    # checks outside the line-rule table (rco.ci.suspects and rco.ci.suspect_diff)
    "minified": ("vendored code", "structure"),
    "decode-then-run": ("obfuscation", "structure"),
    "secret-then-send": ("env and credential exfiltration", "behavior"),
    "gated-risky-call": ("backdoors and time bombs", "behavior"),
    "download-then-chmod": ("download-and-execute", "behavior"),
    "typosquat-name": ("typosquat by name similarity", "text"),
    "typosquat-package": ("typosquat by name similarity", "text"),
    "dep-source": ("install hooks", "structure"),
    "dep-unpinned": ("dependency hygiene", "structure"),
    "action-unpinned": ("dependency hygiene", "structure"),
    "action-branch": ("dependency hygiene", "structure"),
    "action-tag": ("dependency hygiene", "structure"),
    "image-unpinned": ("dependency hygiene", "structure"),
    "lock-alone": ("dependency hygiene", "structure"),
    "auth-removed": ("own-code and workflow vulnerabilities", "structure"),
    "gate-removed": ("malicious workflow steps or PRs", "structure"),
    "test-deleted": ("own-code and workflow vulnerabilities", "structure"),
    "power-gained": ("compromised-version capability changes", "behavior"),
    "vendored-changed": ("vendored code", "structure"),
    "outside-scope": ("own-code and workflow vulnerabilities", "structure"),
    # structure level (card 1498, layer 2)
    "wipe-device": ("destructive logic", "structure"),
    "delete-root-or-home": ("destructive logic", "structure"),
    "fork-bomb": ("destructive logic", "structure"),
    "import-time-call": ("import-time payloads", "structure"),
    "startup-payload": ("persistence", "structure"),
    "shipped-binary": ("shipped binaries", "structure"),
    # behavior level (card 1498, layer 3)
    "spyware-exfil": ("spyware", "behavior"),
    "miner-compute-net": ("miners", "behavior"),
    "home-walk-delete": ("destructive logic", "behavior"),
    "persist-with-net": ("persistence", "behavior"),
    "download-and-run": ("download-and-execute", "behavior"),
    "graph-import-payload": ("import-time payloads", "behavior"),
    "graph-spyware-exfil": ("spyware", "behavior"),
    "graph-secret-exfil": ("env and credential exfiltration", "behavior"),
    "graph-download-exec": ("download-and-execute", "behavior"),
    "graph-miner-net": ("miners", "behavior"),
    "graph-persist-net": ("persistence", "behavior"),
    # agent instruction files (0.3.2)
    "skill-fetch-exec": ("download-and-execute", "text"),
    "skill-decode-exec": ("obfuscation", "text"),
    "skill-secret-exfil": ("env and credential exfiltration", "text"),
    "skill-instruction-override": ("backdoors and time bombs", "text"),
    "skill-hidden-comment": ("obfuscation", "text"),
    "skill-invisible-chars": ("obfuscation", "text"),
}


# Rules from before the matrix that sit in an OUT row. Kept as they are for compatibility;
# retiring them is a separate decision. No new rule may join this list.
LEGACY_OUT: frozenset[str] = frozenset({
    "sql-dyn", "workflow-inject", "cred-literal", "token-shape",
    "tls-off", "auth-open", "test-skip", "debug-on",
    "dep-unpinned", "action-unpinned", "action-branch", "action-tag", "image-unpinned", "lock-alone",
    "auth-removed", "test-deleted", "outside-scope",
})


def coverage_of(rule_id: str) -> tuple[str, str]:
    """(row, level) of a rule or check id, or ("", "") when it declares none."""
    return COVERAGE.get(rule_id, ("", ""))


RULES = tuple(_replace(r, row=COVERAGE.get(r.id, ("", ""))[0], level=COVERAGE.get(r.id, ("", ""))[1])
              for r in RULES)
