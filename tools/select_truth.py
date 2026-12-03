"""Measure and score the shipped-language test-selection fixtures (card 1425).

Each language that ships `rco tests` has a fixture in tests/fixtures/select/LANG/:

- `files/`: a small repo. Every file is stored with a trailing `.fx`, so this
  repo's own pytest and `rco tests` never treat a fixture file as one of our
  tests; the suffix comes off when the fixture is built.
- `truth.json`: `setup` (commands run once per state, before the tests),
  `tests` (each test file of the fixture and the command that runs it alone),
  and `mutations` (`file`, `old`, `new`, and `failed`: the test files whose
  command failed with that one change applied).

`failed` is measured, never written by hand: `python tools/select_truth.py
measure LANG...` builds the fixture, runs every test command on the clean
tree (each must pass), then applies each mutation alone and runs every test
command again. It needs the language's toolchain on PATH.

`score` builds the fixture as a git repo, commits each mutation, asks
`rco tests` for the selection, and counts it against `failed`: a miss is a
failed test file the selection left out. A run-all answer selects every test.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SELECT = ROOT / "tests" / "fixtures" / "select"
SUFFIX = ".fx"


def truth(lang: str) -> dict:
    return json.loads((SELECT / lang / "truth.json").read_text(encoding="utf-8"))


def files(lang: str) -> dict[str, bytes]:
    """The fixture repo: path -> bytes, `.fx` dropped."""
    base = SELECT / lang / "files"
    out = {}
    for p in sorted(base.rglob("*")):
        if p.is_file():
            rel = p.relative_to(base).as_posix()
            if not rel.endswith(SUFFIX):
                raise ValueError(f"{lang}: fixture file {rel} lacks the {SUFFIX} suffix")
            out[rel[: -len(SUFFIX)]] = p.read_bytes()
    return out


def mutate(src: dict[str, bytes], m: dict) -> dict[str, bytes]:
    text = src[m["file"]].decode()
    if text.count(m["old"]) != 1:
        raise ValueError(f"{m['file']}: {m['old']!r} must occur exactly once")
    return {**src, m["file"]: text.replace(m["old"], m["new"]).encode()}


def _write(root: Path, tree: dict[str, bytes]) -> None:
    for rel, body in tree.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(body)


def _run(cmd: str, cwd: Path, log) -> int:
    p = subprocess.run(["bash", "-c", cmd], cwd=cwd, capture_output=True, text=True, timeout=900)
    log.write(f"$ {cmd}\nexit {p.returncode}\n{p.stdout[-4000:]}{p.stderr[-4000:]}\n")
    return p.returncode


def _state(tree: dict[str, bytes], t: dict, log) -> list[str]:
    """Failed test files for one tree, each run in a fresh copy."""
    with tempfile.TemporaryDirectory(prefix="rco-truth-") as d:
        root = Path(d)
        _write(root, tree)
        for cmd in t.get("setup", []):
            if _run(cmd, root, log):
                return sorted(t["tests"])  # a build that breaks fails every test
        return sorted(f for f, cmd in t["tests"].items() if _run(cmd, root, log))


def measure(lang: str, log) -> dict:
    t, src = truth(lang), files(lang)
    log.write(f"## {lang} base\n")
    broken = _state(src, t, log)
    if broken:
        raise SystemExit(f"{lang}: the clean fixture fails {broken}; fix the fixture first")
    for m in t["mutations"]:
        log.write(f"## {lang} {m['file']}: {m['old']!r} -> {m['new']!r}\n")
        m["failed"] = _state(mutate(src, m), t, log)
    (SELECT / lang / "truth.json").write_text(json.dumps(t, indent=1) + "\n", encoding="utf-8")
    return t


@dataclass(frozen=True)
class Row:
    file: str
    failed: tuple[str, ...]
    selected: tuple[str, ...]  # test files of the suite that rco tests picked
    run_all: bool

    @property
    def misses(self) -> tuple[str, ...]:
        return tuple(f for f in self.failed if f not in self.selected)


def score(lang: str, work: Path) -> list[Row]:
    from rco.ci.affected import affected
    from rco.core import fixture
    t, src = truth(lang), files(lang)
    suite = sorted(t["tests"])
    repo, base = fixture.make_repo(work / lang, src)
    rows = []
    for m in t["mutations"]:
        head = fixture.commit(repo, mutate(src, m), message=m["file"])
        got = affected(repo, base, head)
        picked = suite if got.run_all else [f for f in suite if f in set(got.tests)]
        rows.append(Row(m["file"], tuple(m["failed"]), tuple(picked), got.run_all))
        fixture.git(repo, "reset", "-q", "--hard", base)
    return rows


def languages() -> list[str]:
    return sorted(p.name for p in SELECT.iterdir() if (p / "truth.json").is_file())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("measure")
    m.add_argument("langs", nargs="*")
    m.add_argument("--log", default="-")
    s = sub.add_parser("score")
    s.add_argument("langs", nargs="*")
    a = ap.parse_args(argv)
    langs = a.langs or languages()
    if a.cmd == "measure":
        log = sys.stdout if a.log == "-" else open(a.log, "a", encoding="utf-8")
        for lang in langs:
            t = measure(lang, log)
            print(lang, [(x["file"], x["failed"]) for x in t["mutations"]], file=sys.stderr)
        return 0
    work = Path(tempfile.mkdtemp(prefix="rco-score-"))
    try:
        tot = {"failed": 0, "selected": 0, "hit": 0, "suite": 0, "misses": 0}
        for lang in langs:
            for r in score(lang, work):
                hit = len(set(r.failed) & set(r.selected))
                tot["failed"] += len(r.failed)
                tot["selected"] += len(r.selected)
                tot["hit"] += hit
                tot["suite"] += len(truth(lang)["tests"])
                tot["misses"] += len(r.misses)
                print(json.dumps({"lang": lang, "file": r.file, "failed": list(r.failed),
                                  "selected": list(r.selected), "run_all": r.run_all,
                                  "misses": list(r.misses)}))
        print(json.dumps({"total": tot}))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    raise SystemExit(main())
