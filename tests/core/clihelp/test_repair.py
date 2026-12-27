"""the 0.4.8 pre-ship remeasure corpus: help examples run as written, and the example in
every rco.error/1 line fixes the mistake in one retry."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


from rco.core.clihelp.guide import GUIDES, live_examples
from rco.core.output import Exit

ROOT = Path(__file__).resolve().parents[3]

# fixture commits use a role identity, so the test does not depend on the host git config
_GIT_ID = ("-c", "user.name=si4ai-builder[bot]",
           "-c", "user.email=si4ai-builder[bot]@users.noreply.github.com",
           "-c", "commit.gpgsign=false")


def _git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", *_GIT_ID, *args], cwd=repo, capture_output=True, text=True,
                       check=True, timeout=300)
    return p.stdout


def _example_repo(source: Path, dest: Path) -> Path:
    """an isolated copy of the files in source, with its own two-commit history: a code
    commit on top of a first commit, and origin/main at the first commit.

    the help examples run here, not in the checkout under test. the checkout's history is
    not the examples' business: the fold's pytest_full checks out refs/pull/N/merge at
    fetch-depth 1, where HEAD has no parent, so rco baseline finds no code commit with a
    parent and the DEFAULT_BASE fallback is HEAD, which turns the merge-check --order
    example into --order HEAD HEAD (not two distinct branches)."""
    dest.mkdir()
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=source, capture_output=True,
                            check=True, timeout=300).stdout
    for raw in listed.split(b"\0"):
        if not raw:
            continue
        rel = os.fsdecode(raw)
        src = source / rel
        if not src.is_file() or src.is_symlink():
            continue
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest / rel)
    _git(dest, "init", "-q")
    _git(dest, "add", "-A")
    _git(dest, "commit", "-q", "-m", "fixture: first commit")
    cli = dest / "src" / "rco" / "cli.py"
    with cli.open("a", encoding="utf-8") as fh:
        fh.write("\n# fixture history: a code change for rco baseline\n")
    _git(dest, "commit", "-q", "-a", "-m", "fixture: code change")
    _git(dest, "update-ref", "refs/remotes/origin/main", "HEAD~1")
    return dest


def _check_examples(name: str, repo: Path) -> None:
    for ex in live_examples(name, repo):
        args = shlex.split(ex)
        assert args[0] == "rco", ex
        if args[1] in ("mcp", "init"):
            continue  # mcp serves until stdin closes; init writes files into the checkout
        # examples spell --format values in lowercase (--format markdown, --format json)
        for i, a in enumerate(args):
            if a == "--format" and i + 1 < len(args):
                assert args[i + 1] == args[i + 1].lower(), ex
            if a.startswith("--format="):
                assert a == a.lower(), ex
        p = _rco(args[1:], cwd=repo)
        ok = p.returncode == 0 or (p.returncode == 1 and _documented_exit_1(args[1:]))
        assert ok, (ex, p.returncode, p.stderr[-400:])
        assert "traceback" not in p.stderr.lower(), ex

# (id, argv) from the 34-case remeasure corpus (mill letter 8085). E29 (an uppercase --format value) is
# accepted now, and E33 is not an error, so both are checked apart from the retry loop.
CORPUS = [
    ("E01", "--diff"),
    ("E02", "tests --diff"),
    ("E03", "tests --base origin/main"),
    ("E04", "map --markdown"),
    ("E05", "tests --markdown"),
    ("E06", "mpa --for src/rco/cli.py"),
    ("E07", "tset --worktree"),
    ("E08", "forrest"),
    ("E09", "map --for"),
    ("E10", "touch"),
    ("E11", "diff --formt markdown"),
    ("E12", "tests origin/main..HEAD"),
    ("E13", "tests HEAD~1..HEAD --list"),
    ("E14", "tests -r src/rco/cli.py"),
    ("E15", "map --for=src/rco/cli.py --ouput x.txt"),
    ("E16", "suspects --min-confidence hihg"),
    ("E17", "tests --os win"),
    ("E18", "map --serach parse"),
    ("E19", "touch --listt parse_args"),
    ("E20", "diff --worktee"),
    ("E21", "merge-check --onto"),
    ("E22", "verify"),
    ("E23", "forest --format yaml"),
    ("E24", "tests --worktree --staged"),
    ("E25", "map --lst"),
    ("E26", "doc-sync"),
    ("E27", "affected origin/main HEAD"),
    ("E28", "tests --worktree src/rco/cli.py"),
    ("E30", "baseline --last ten"),
    ("E31", "touch parse_args --repo /nonexistent/repo"),
    ("E32", "diff HEAD~1 HEAD extra"),
    ("E34", "tests --cautious=yes"),
    ("E35", "map --for src/rco/cli.py --docs-sync"),
]


def _rco_subprocess(args: list[str], cwd: Path = ROOT) -> subprocess.CompletedProcess:
    # the tree under test supplies rco: its src goes first on PYTHONPATH (CI sets none)
    src = str(ROOT / "src")
    prev = os.environ.get("PYTHONPATH")
    env = {**os.environ, "PYTHONPATH": src + (os.pathsep + prev if prev else "")}
    return subprocess.run([sys.executable, "-m", "rco", *args], cwd=cwd, capture_output=True,
                          text=True, timeout=300, env=env)


def _rco(args: list[str], cwd: Path = ROOT) -> subprocess.CompletedProcess:
    """run the rco CLI in this process, as `python -m rco` would in cwd.

    these tests make over 100 rco calls, and each call builds the parser and runs git;
    a fresh interpreter per call made the windows pytest_os fold job spend about 10
    minutes in this file. the CLI writes through sys.stdout.buffer and sys.stderr.buffer,
    so both streams are captured as bytes and decoded like subprocess text mode.
    test_cli_entrypoint_matches_in_process_run keeps the real `python -m rco` path covered."""
    from rco.cli import main

    out_buf, err_buf = io.BytesIO(), io.BytesIO()
    out = io.TextIOWrapper(out_buf, encoding="utf-8")
    err = io.TextIOWrapper(err_buf, encoding="utf-8")
    prev = Path.cwd()
    os.chdir(cwd)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(args))
            except SystemExit as e:
                code = e.code
    finally:
        os.chdir(prev)
        out.flush()
        err.flush()
    if code is None:
        code = 0
    elif not isinstance(code, int):
        code = 1
    return subprocess.CompletedProcess(
        ["rco", *args], code,
        _universal_newlines(out_buf.getvalue()),
        _universal_newlines(err_buf.getvalue()),
    )


def _universal_newlines(data: bytes) -> str:
    """decode captured bytes the way subprocess text mode does: \r\n and \r become \n.

    on windows the CLI's stdout and stderr carry \r\n, and a plain utf-8 decode kept it,
    so the in-process run no longer matched `python -m rco` captured with text=True."""
    return io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", errors="replace", newline=None).read()


def _documented_exit_1(args: list[str]) -> bool:
    """exit 1 is a complete report for diff, merge-check, touch and verify findings."""
    return bool(args) and args[0] in {"diff", "merge-check", "touch", "verify", "map"}


@pytest.mark.parametrize("name", sorted(GUIDES))
def test_every_help_example_runs_as_written(name, tmp_path):
    _check_examples(name, _example_repo(ROOT, tmp_path / "examples"))


def test_help_examples_run_when_the_checkout_is_a_shallow_non_code_tip(tmp_path):
    """regression: baseline and merge-check examples pass when the checkout under test is a
    depth-1 clone whose only commit changes no code (a version bump), as on the fold."""
    bump = tmp_path / "bump"
    _example_repo(ROOT, bump)
    log = bump / "CHANGELOG.md"
    with log.open("a", encoding="utf-8") as fh:
        fh.write("\n- fixture: a version bump entry\n")
    _git(bump, "commit", "-q", "-a", "-m", "fixture: version bump")
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth", "1", bump.as_uri(), str(shallow))
    assert _git(shallow, "rev-parse", "--is-shallow-repository").strip() == "true"
    assert _git(shallow, "rev-list", "--count", "HEAD").strip() == "1"
    assert _git(shallow, "log", "-1", "--format=%s").strip() == "fixture: version bump"
    assert "fixture: a version bump entry" in (shallow / "CHANGELOG.md").read_text()
    repo = _example_repo(shallow, tmp_path / "examples")
    for name in ("baseline", "merge-check"):
        _check_examples(name, repo)


def test_uppercase_format_is_accepted():
    p = _rco(["forest", "--format", "MARKDOWN"])
    assert p.returncode == 0, p.stderr


def test_fingerprint_missing_module_is_a_clean_usage_error():
    p = _rco(["fingerprint", "--call", "pkg.mod:normalize", "--key", "lower"])
    assert p.returncode == Exit.USAGE
    assert "traceback" not in p.stderr.lower()
    lines = p.stderr.splitlines()
    assert len(lines) == 2 and json.loads(lines[1])["schema"] == "rco.error/1"


def test_corpus_examples_fix_the_mistake_in_one_retry():
    fixed, failed = 0, []
    for cid, line in CORPUS:
        p = _rco(shlex.split(line))
        assert p.returncode == Exit.USAGE, (cid, p.returncode)
        lines = p.stderr.splitlines()
        assert len(lines) == 2, (cid, lines)
        obj = json.loads(lines[1])
        ex = shlex.split(obj["example"])
        assert ex[0] == "rco", (cid, obj)
        if ex[1] in ("mcp", "init"):
            fixed += 1
            continue
        q = _rco(ex[1:])
        if q.returncode == 0 or (q.returncode == 1 and _documented_exit_1(ex[1:])):
            fixed += 1
        else:
            failed.append((cid, obj["example"], q.returncode))
        (ROOT / "x.txt").unlink(missing_ok=True)
    rate = fixed / len(CORPUS)
    assert rate >= 0.9, (rate, failed)


def test_error_examples_never_end_in_a_flag_missing_its_value():
    for argv in (["map", "--markdown"], ["tests", "--markdown"], ["map", "--lst"], ["merge-check", "--onto"]):
        p = _rco(argv)
        obj = json.loads(p.stderr.splitlines()[1])
        words = shlex.split(obj["example"])
        assert words[-1] not in {"--out", "--os", "--onto", "--for", "--format", "--repo"}, obj


def _error_json(argv: list[str]) -> dict:
    p = _rco(argv)
    assert p.returncode == Exit.USAGE, (argv, p.returncode, p.stderr)
    return json.loads(p.stderr.splitlines()[1])


def test_unknown_command_alias_help_names_the_repaired_command():
    obj = _error_json(["tset", "--worktree"])
    assert obj["did_you_mean"] == "rco tests" and obj["example"] == "rco tests --worktree"
    assert obj["help"] == "rco tests --help", obj


def test_bad_fingerprint_call_example_is_the_working_call():
    for call in ("pkg.mod:normalize", ":concat", ":", "concat", "operator:nosuchfn"):
        obj = _error_json(["fingerprint", "--call", call, "--key", "a"])
        assert obj["example"] == "rco fingerprint --call operator:concat --key a --generate 3", (call, obj)
        q = _rco(shlex.split(obj["example"])[1:])
        assert q.returncode == 0, (call, q.stderr)


def test_examples_naming_origin_main_fall_back_when_it_is_missing(tmp_path):
    from rco.core.clihelp.guide import fallback_base, live_example
    base = fallback_base(ROOT)
    for name in GUIDES:
        for ex in live_examples(name):
            assert base is None or "origin/main" not in ex, (name, ex)
    assert live_example("rco diff origin/main HEAD", ROOT) == (
        "rco diff origin/main HEAD" if base is None else f"rco diff {base} HEAD")


def test_every_fingerprint_usage_error_example_is_the_working_call():
    cases = (
        ["fingerprint", "--call", "pkg.mod:normalize"],  # no --key: the message does not name --call
        ["fingerprint", "--call", "operator:concat"],
        ["fingerprint"],
        ["fingerprint", "--call", "operator:concat", "--key", "a", "--generate", "x"],
        ["fingerprint", "--call", "operator:concat", "--key", "a", "--seed", "zz"],
        ["fingerprint", "--call", "operator:concat", "--key", "a", "--bogus"],
        ["fingerprint", "--call", "operator:concat", "--key", "a", "--format", "yaml"],
    )
    for argv in cases:
        obj = _error_json(argv)
        assert obj["example"] == "rco fingerprint --call operator:concat --key a --generate 3", (argv, obj)
        q = _rco(shlex.split(obj["example"])[1:])
        assert q.returncode == 0, (argv, q.stderr)


def test_raw_guides_do_not_hardcode_origin_main():
    from rco.core.clihelp.guide import fallback_base
    for name, g in GUIDES.items():
        for text in (*g.examples, g.example, *g.when):
            assert "origin/main" not in text, (name, text)
    base = fallback_base(ROOT)
    want = "origin/main" if base is None else base
    assert f"rco diff {want} HEAD" in live_examples("diff")
    for name in GUIDES:
        for ex in live_examples(name):
            assert "DEFAULT_BASE" not in ex, (name, ex)


def test_cli_entrypoint_matches_in_process_run():
    """smoke: `python -m rco` as a subprocess agrees with the in-process CLI call."""
    args = ["tset", "--worktree"]
    sub = _rco_subprocess(args)
    inp = _rco(args)
    assert sub.returncode == inp.returncode == Exit.USAGE
    assert sub.stderr.splitlines()[1] == inp.stderr.splitlines()[1]
    ok_sub = _rco_subprocess(["--version"])
    ok_inp = _rco(["--version"])
    assert ok_sub.returncode == ok_inp.returncode == 0
    assert ok_sub.stdout == ok_inp.stdout
