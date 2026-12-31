"""Card 1594 step 1: file content is read in one place.

File content is read only inside a content source (rco.core.reader.GitSource, over
rco.core.gitread); callers get views of it through rco.core.reader and rco.core.sources.
This test lists every call site in src/rco that reads file content (a blob, a work-tree or
host file, git cat-file|show|archive|grep|diff) and fails when one sits outside a source
module and is not named in EXEMPT. EXEMPT counts sites per file, so a new site in a listed
file fails too. All direct blob readers have moved onto the reader; no "blob" exemptions remain.

rco's own call index (rco.core.contract.call_sites) only says which files name a function
(first use per file, no receiver, no arguments), so it cannot tell Path.read_bytes on a
repo path from one on a config path, or see the "cat-file" argument of _git(...); this
test is a plain AST walk.
"""
from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "rco"
SOURCES = {"core/gitread.py", "core/reader.py"}  # the git source: the only code that reads content
BLOB_FUNCS = {"read_blobs", "_read_blobs"}
FILE_FUNCS = {"read_bytes", "read_text", "read_outside"}
GIT_RUNNERS = {"_git", "run", "check_output", "check_call", "Popen"}
GIT_CONTENT = {"cat-file", "show", "archive", "grep", "diff", "blame"}
KINDS = {"own", "named", "worktree", "git"}

# file -> (sites, kind, why). kinds: own (rco's config, store, hooks, source), named (a file
# the user names on the command line), worktree (a work-tree or host file, not a commit),
# git (a git call that returns no file content)
EXEMPT: dict[str, tuple[int, str, str]] = {
    "models/rco_suspects/__init__.py": (2, "own", "the bundled rco_suspects model JSON shipped as package data"),
    "models/rco_suspects/features.py": (1, "own", "the bundled rco_suspects feature schema shipped as package data"),
    "models/rco_concepts/__init__.py": (2, "own", "the bundled rco_concepts shadow model JSON and an override model directory"),
    "models/rco_concepts/cycle10.py": (3, "own", "the bundled rco_concepts cycle 10 shadow model JSON and an override model directory"),
    "core/config.py": (1, "own", "rco.toml"),
    "core/sources.py": (1, "own", "rco's own source files, for the code hash of a cache key"),
    "core/textio.py": (1, "own", "read_outside: the helper the own and named reads share"),
    "store/sqlite.py": (1, "own", "the store's exclude file"),
    "init/agents.py": (2, "own", "the agent and aider config files rco init edits"),
    "init/apply.py": (3, "own", "the post-merge hook rco init inspects and updates"),
    "notice_heads.py": (1, "named", "the --pulls file"),
    "ci/overlap.py": (1, "named", "the file named on the command line"),
    "ci/touch/symbols.py": (1, "named", "the --from-file list of planned symbols"),
    "ci/live.py": (1, "named", "the file named on the command line"),
    "measure/metrics/validate.py": (1, "named", "files named on the command line"),
    "ci/env.py": (2, "worktree", "host and work-tree files that tell the test environment"),
    "ci/fingerprint_run.py": (1, "worktree", "the fingerprint corpus under the work tree"),
    "lang/docker/env.py": (2, "worktree", "env probe: work-tree files"),
    "lang/js/envprobe.py": (2, "worktree", "env probe: work-tree files"),
    "lang/jvm_testenv.py": (2, "worktree", "env probe: work-tree files"),
    "lang/proto/env.py": (1, "worktree", "env probe: work-tree files"),
    "lang/ruby/envprobe.py": (1, "worktree", "env probe: work-tree files"),
    "lang/rust/env.py": (1, "worktree", "env probe: work-tree files"),
    "lang/swift/testenv.py": (1, "worktree", "env probe: work-tree files"),
    "lang/terraform/env.py": (2, "worktree", "env probe: work-tree files"),
    "ci/passed.py": (1, "git", "cat-file -e: whether a tree exists"),
    "core/update.py": (1, "git", "diff --name-only: paths, no content"),
    "measure/tasks/commit_tasks.py": (3, "git", "git grep and diff: the adapter's search and diff, until decided"),
}


def _call_name(call: ast.Call) -> str | None:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)


def _is_file_open(call: ast.Call) -> bool:
    """The builtin open() or os.open(); ZipFile.open() on bytes in memory is not a file read."""
    f = call.func
    if isinstance(f, ast.Name):
        return f.id == "open"
    return isinstance(f, ast.Attribute) and f.attr == "open" and isinstance(f.value, ast.Name) \
        and f.value.id == "os"


def _opens_to_read(call: ast.Call) -> bool:
    """open(...) that does not write (no w/a/x mode, no O_WRONLY flag)."""
    if not _is_file_open(call):
        return False
    for a in (*call.args, *(k.value for k in call.keywords)):
        for n in ast.walk(a):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and set(n.value) & set("wax") \
                    and len(n.value) <= 3:
                return False
            if isinstance(n, ast.Attribute) and n.attr in ("O_WRONLY", "O_RDWR", "O_CREAT"):
                return False
    return True


def read_sites(root: Path = SRC) -> dict[str, list[int]]:
    """file (relative to root) -> the lines of its calls that read file content."""
    out: dict[str, list[int]] = {}
    for p in sorted(root.rglob("*.py")):
        rel = p.relative_to(root).as_posix()
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call):
                continue
            name = _call_name(n)
            words = {a.value for a in ast.walk(n) if isinstance(a, ast.Constant) and isinstance(a.value, str)}
            if name in BLOB_FUNCS | FILE_FUNCS or _opens_to_read(n) \
                    or (name in GIT_RUNNERS and words & GIT_CONTENT):
                out.setdefault(rel, []).append(n.lineno)
    return out


def test_no_blob_exemptions_remain():
    left = {f: why for f, (_, k, why) in EXEMPT.items() if k == "blob"}
    assert not left, f"direct blob readers still exempt: {left}"


def test_every_exemption_names_a_known_kind():
    bad = {f: k for f, (_, k, _) in EXEMPT.items() if k not in KINDS}
    assert not bad, bad


def test_no_code_reads_file_content_outside_the_reader():
    sites = {f: v for f, v in read_sites().items() if f not in SOURCES}
    extra = {f: v for f, v in sites.items() if f not in EXEMPT}
    assert not extra, ("read file content through rco.core.reader, "
                       f"not directly: {extra}")
    grown = {f: (len(v), EXEMPT[f][0]) for f, v in sites.items() if len(v) > EXEMPT[f][0]}
    assert not grown, f"more read sites than EXEMPT names (found, named): {grown}"


def test_every_exemption_still_reads():
    sites = read_sites()
    gone = {f: (len(sites.get(f, ())), n) for f, (n, _, _) in EXEMPT.items() if len(sites.get(f, ())) < n}
    assert not gone, f"fewer read sites than named (found, named); lower or delete the entry: {gone}"


def test_the_check_sees_each_way_of_reading(tmp_path):
    (tmp_path / "x.py").write_text(
        "import os, subprocess, zipfile\nfrom pathlib import Path\n"
        "def f(repo, p, z):\n"
        "    gitread.read_blobs(repo, [1])\n"
        "    Path(p).read_text()\n"
        "    open(p)\n"
        "    open(p, 'rb')\n"
        "    subprocess.run(['git', 'show', 'HEAD:a'])\n"
        "    _git(repo, 'cat-file', '-p', 'x')\n"
        "    open(p, 'wb')\n"
        "    _git(repo, 'rev-parse', 'HEAD')\n"
        "    zipfile.ZipFile(z).open('m')\n"
        "    os.open(p, os.O_RDONLY)\n")
    assert read_sites(tmp_path) == {"x.py": [4, 5, 6, 7, 8, 9, 13]}
