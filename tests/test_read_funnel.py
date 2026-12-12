"""Cards 1590-1592: file content is read in one place.

File content is read only inside a content source (rco.core.reader.GitSource, over
rco.core.gitread); callers get views of it through rco.core.sources (blob_facts / per_blob /
Sources), where the facts store answers first and only a miss reads the blob. This test lists
every call site in src/rco that reads file content (a blob, a work-tree or host file,
`git cat-file|show|archive|grep|diff`) and fails when one sits outside a source module and is
not named in EXEMPT. EXEMPT counts sites per file, so a
new site in a listed file fails too. The "blob" entries are direct blob readers still to move
onto the funnel; the list may only shrink.

rco's own call index (rco.core.contract.call_sites) only says which files name a function
(first use per file, no receiver, no arguments), so it cannot tell `Path.read_bytes` on a
repo path from one on a config path, or see the `"cat-file"` argument of `_git(...)`; this
test is a plain AST walk. Gap: a `rco calls` query (every site of a call by name, receiver
and literal argument, with path:line) would make it one rco check.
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

# file -> (sites, kind, why). kinds: own (rco's config, store, hooks, source), named (a file
# the user names on the command line), worktree (a work-tree or host file, not a commit),
# git (a git call that returns no file content), blob (a direct blob reader, to move)
EXEMPT: dict[str, tuple[int, str, str]] = {
    "core/config.py": (1, "own", "rco.toml"),
    "core/sources.py": (1, "own", "rco's own source files, for the code hash of a cache key"),
    "core/textio.py": (1, "own", "read_outside: the helper the own and named reads share"),
    "store/sqlite.py": (1, "own", "the store's exclude file"),
    "init.py": (5, "own", "the post-merge hook and the agent file rco init edits"),
    "ci/suspects.py": (2, "own", "1: rco's own source, for a cache key; 1: blob (see below)"),
    "notice_heads.py": (1, "named", "the --pulls file"),
    "ci/check.py": (1, "named", "the claimed rco.map or rco.forest file"),
    "ci/overlap.py": (1, "named", "the file named on the command line"),
    "ci/live.py": (1, "named", "the file named on the command line"),
    "measure/metrics.py": (4, "named", "2: files named on the command line; 2: blob (see below)"),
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
    "ci/passed.py": (1, "git", "`cat-file -e`: whether a tree exists"),
    "core/update.py": (1, "git", "`diff --name-only`: paths, no content"),
    "core/build.py": (2, "blob", "pack build"),
    "core/modules.py": (1, "blob", "module facts"),
    "core/pack.py": (1, "blob", "call-site index, base files"),
    "core/record.py": (1, "blob", "token estimate of one blob"),
    "measure/baseline.py": (1, "blob", "baseline counts"),
    "measure/tasks.py": (4, "blob", "1 read_blobs; 3 git grep and diff"),
    "ci/suspect_diff.py": (1, "blob", "suspect diff"),
    "ci/affected.py": (1, "blob", "ci_text, inside the store's miss path"),
    "ci/fingerprint.py": (1, "blob", "git archive of the tree"),
    "prose/__init__.py": (1, "blob", "prose"),
}


def _call_name(call: ast.Call) -> str | None:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)


def _opens_to_read(call: ast.Call) -> bool:
    """open(...) or os.open(...) that does not write (no w/a/x mode, no O_WRONLY flag)."""
    for a in (*call.args, *(k.value for k in call.keywords)):
        for n in ast.walk(a):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and set(n.value) & set("wax") \
                    and len(n.value) <= 3:
                return False
            if isinstance(n, ast.Attribute) and n.attr in ("O_WRONLY", "O_RDWR", "O_CREAT"):
                return False
    return not any(k.arg == "fileobj" for k in call.keywords)  # tarfile.open on bytes in memory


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
            if name in BLOB_FUNCS | FILE_FUNCS or (name == "open" and _opens_to_read(n)) \
                    or (name in GIT_RUNNERS and words & GIT_CONTENT):
                out.setdefault(rel, []).append(n.lineno)
    return out


def test_no_code_reads_file_content_outside_the_funnel():
    sites = {f: v for f, v in read_sites().items() if f not in SOURCES}
    extra = {f: v for f, v in sites.items() if f not in EXEMPT}
    assert not extra, ("read blobs through rco.core.sources (blob_facts / per_blob / Sources), "
                       f"not directly: {extra}")
    grown = {f: (len(v), EXEMPT[f][0]) for f, v in sites.items() if len(v) > EXEMPT[f][0]}
    assert not grown, f"more read sites than EXEMPT names (found, named): {grown}"


def test_every_exemption_still_reads():
    sites = read_sites()
    gone = {f: (len(sites.get(f, ())), n) for f, (n, _, _) in EXEMPT.items() if len(sites.get(f, ())) < n}
    assert not gone, f"fewer read sites than named (found, named); lower or delete the entry: {gone}"


def test_the_check_sees_each_way_of_reading(tmp_path):
    (tmp_path / "x.py").write_text(
        "import subprocess\nfrom pathlib import Path\n"
        "def f(repo, p):\n"
        "    gitread.read_blobs(repo, [1])\n"
        "    Path(p).read_text()\n"
        "    open(p)\n"
        "    open(p, 'rb')\n"
        "    subprocess.run(['git', 'show', 'HEAD:a'])\n"
        "    _git(repo, 'cat-file', '-p', 'x')\n"
        "    open(p, 'wb')\n"
        "    _git(repo, 'rev-parse', 'HEAD')\n")
    assert read_sites(tmp_path) == {"x.py": [4, 5, 6, 7, 8, 9]}
