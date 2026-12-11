"""What `rco fingerprint` computes: one hash per key of a function's output over a fixed corpus.

Standard library only, and run as a script by path under `python -I`, so it never imports
rco: the code it measures is the tree it runs in (--path), not the rco that started it.
`rco fingerprint` passes the settings as one JSON argument; stdout is a JSON object of
key to sha256, the shape `[[tests.fingerprint]]` reads (rco.ci.fingerprint).

The function is called as `func(text, arg)` for every corpus text and every key. The
corpus is every readable text file under a directory, the string constants of the
Python files among them (one use of `ast`: a Python callable is what can be called),
and seeded random text joined from the given pieces. Two runs on the same tree print
the same bytes.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import random
import sys
from pathlib import Path

# This file runs as a script under `python -I`, which drops the script directory and
# PYTHONPATH from sys.path, so `import rco` fails. Load the one text boundary by path.
_spec = importlib.util.spec_from_file_location(
    "textio", Path(__file__).resolve().parents[1] / "core" / "textio.py")
textio = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(textio)

MAX_BYTES = 200_000


def texts(root: Path, directory: str, constants: bool, generate: int, seed: int,
          pieces: list[str], longest: int) -> list[str]:
    """The corpus, in a fixed order: each file, then its string constants; then the generated."""
    out: list[str] = []
    for p in sorted((root / directory).rglob("*")) if directory else []:
        if not p.is_file() or p.stat().st_size > MAX_BYTES or "__pycache__" in p.parts:
            continue
        try:
            text = textio.normalize_newlines(textio.decode_outside(textio.read_outside(p)))
        except OSError:
            continue
        out.append(text)
        if constants and p.suffix == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            out += [n.value for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) > 1]
    rnd = random.Random(seed)
    out += ["".join(rnd.choice(pieces) for _ in range(rnd.randint(1, longest))) for _ in range(generate)]
    return out


def _attr(spec: str):
    """`pkg.mod:name.attr` -> the object, or None when the module has no such attribute."""
    mod, _, name = spec.partition(":")
    obj = importlib.import_module(mod)
    for part in name.split("."):
        obj = getattr(obj, part, None)
        if obj is None:
            return None
    return obj


def keys_of(cfg: dict) -> dict[str, str]:
    """key name -> the argument the function gets: the keys of --keys-from, then each --key."""
    got: dict[str, str] = {}
    for spec in cfg["keys_from"]:
        src = _attr(spec)
        for k in () if src is None else src:
            got[str(k)] = str(k)
    for k in cfg["keys"]:
        name, eq, arg = k.partition("=")
        got[name] = arg if eq else name
    return got


def fingerprint(cfg: dict, root: Path) -> dict[str, str]:
    for p in reversed(cfg["path"]):
        sys.path.insert(0, str(root / p))
    func = _attr(cfg["call"])
    if not callable(func):
        raise SystemExit(f"rco fingerprint: {cfg['call']} is not a callable")
    keys = keys_of(cfg)
    corpus = texts(root, cfg["dir"], cfg["py_strings"], cfg["generate"], cfg["seed"],
                   cfg["pieces"], cfg["max_pieces"])
    out: dict[str, str] = {}
    for name in sorted(keys):
        h = hashlib.sha256()
        for t in corpus:
            r = func(t, keys[name])
            got = tuple(getattr(r, f) for f in cfg["fields"]) if cfg["fields"] else r
            h.update(textio.key_bytes(repr(got)))
        out[name] = h.hexdigest()
    return out


def main(argv: list[str]) -> int:
    textio.Output.stdout(textio.json_text(fingerprint(json.loads(argv[0]), Path.cwd()), sort_keys=True), end="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
