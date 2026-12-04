"""Fingerprint of rco.lang.engine.scan, one hash per scanner mode (rco.toml).

`rco tests` runs this on the BASE tree and the HEAD tree when a change touches
only the shared scanner (`[[tests.fingerprint]]` in rco.toml), and keeps the
tests of the modes whose output changed (rco.ci.fingerprint). Run from the top
of a tree; prints {"kotlin": sha256, ...}.

The inputs, the same for every mode: every text file under tests/ (fixtures,
golden files, test data), every string constant in the test files, and seeded
generated text joined from the pieces scanners treat specially. A mode's
hash covers its scan of all of them. Not the source under src/: the change
under test is there, and the inputs must be the same on both trees.
"""
from __future__ import annotations

import ast
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path.cwd()
MODES = ("c", "csharp", "css", "go", "java", "js", "kotlin", "php", "ruby", "rust", "sh", "swift")
# pieces scanners treat specially, joined at random: quotes and their runs, string
# prefixes, templates, comments, heredocs, escapes, brackets
PIECES = ('"', '""', '"""', '""""', "'", "'''", "`", "${", "#{", "{", "}", "(", ")", "[", "]",
          "/*", "*/", "//", "#", "--", "<<", "<<EOF", "EOF", "\\", "\n", "\t", " ", "a", "x1",
          "r", "b", "f", "@", "$", "?", ":", ";", "=", "/", "*", "<", ">", "%", "|", "&")
MAX_BYTES = 200_000


def _texts() -> list[str]:
    out: list[str] = []
    for p in sorted((ROOT / "tests").rglob("*")):
        if not p.is_file() or p.stat().st_size > MAX_BYTES or "__pycache__" in p.parts:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        out.append(text)
        if p.suffix == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            out += [n.value for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) > 1]
    rnd = random.Random(1478)
    out += ["".join(rnd.choice(PIECES) for _ in range(rnd.randint(1, 40))) for _ in range(8000)]
    return out


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from rco.lang import engine
    modes = tuple(sorted(getattr(engine, "_LEXERS", {}) or MODES)) + ("",)
    texts = _texts()
    out = {}
    for mode in modes:
        h = hashlib.sha256()
        for t in texts:
            s = engine._scan(t, mode)  # uncached: the memo layer is not what is measured
            h.update(repr((s.code, s.nc, s.comments, s.depth)).encode())
        out[mode or "plain"] = h.hexdigest()
    print(json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
