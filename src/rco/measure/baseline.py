"""`rco baseline`: a per-commit token estimate on this repo (card 1396).

No flags: rco's estimate is the outlined changed parts of the files each
commit changed (rco map --for those files against the parent; card 1390
parts), not the full file and not the import neighborhood. `--grep` runs
one fixed ctags -x plus a grep for those tag names inside the same files.
`--last` / `--since` pick the commits; `--pr N` uses that pull request's
base..head commits. Both methods share the same commits, skip rules and
JSON shape (`commits[]` by sha, plus a summary). Nothing is replayed.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import tempfile
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator
from urllib.parse import urlparse

from rco import __version__
from rco.ci.affected import is_code
from rco.core import canon, gitread, memo, textio
from rco.core.diff import changed_paths
from rco.core.forest_model import pack_to_obj
from rco.core.output import Exit, UsageError, timed
from rco.measure.metrics import _regular

_DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _median(xs: list[int]) -> float | int:
    m = statistics.median(xs)
    return int(m) if float(m).is_integer() else m


@contextmanager
def _no_scope() -> Iterator[None]:
    yield

SCHEMA = "rco.baseline/1"
METHOD_RCO = "rco"
METHOD_GREP = "grep"
INSTALL_CTAGS = "install universal-ctags (the ctags binary) to use --grep"


def assumptions(method: str, tokenizer: str, is_estimate: bool) -> list[str]:
    tok = (f"tokens are chars/4 (estimate); install tiktoken for real counts"
           if is_estimate else f"tokens are counted with {tokenizer}")
    if method == METHOD_GREP:
        how = (
            "grep method: ctags -x on the changed files, then grep -n -H -F "
            "for those tag names inside the same files; tokens count both outputs"
        )
    else:
        how = (
            "rco method: tokens of the outlined parts of the files the commit "
            "changed (the parts list rco map --for emits against the parent), "
            "not the full file and not the import neighborhood"
        )
    return [
        "an estimate from the files each commit changed, not a measurement of an agent",
        "only those files: no import neighbors, no callers",
        how,
        "both methods use the same commits and the same skip rules",
        "files and parts are read at the commit itself, built from git with no store",
        tok,
    ]


@dataclass(frozen=True)
class BaselineReport:
    obj: dict

    def to_obj(self) -> dict:
        return self.obj

    def exit_code(self) -> Exit:
        return Exit.OK

    def to_markdown(self) -> str:
        o, s = self.obj, self.obj["summary"]
        method = o["method"]
        scope = f"since {o['since']}" if o.get("since") else "commits"
        pr = f", pr {o['pr']}" if o.get("pr") is not None else ""
        out = [
            f"# rco baseline  (method={method}, HEAD={o['head'][:7]}, "
            f"n={s['n']} {scope}{pr})",
            "",
            f"median tokens per commit: {s['median_tokens']} "
            f"({o['tokenizer']}).",
        ]
        if o.get("skipped"):
            out.append(f"skipped {o['skipped']} commit(s): a root commit, "
                       "only deletions, or more code files than --max-files.")
        out += ["", "| sha | files | tokens |", "|---|---|---|"]
        for c in o["commits"]:
            out.append(f"| {c['sha']} | {c['files']} | {c['tokens']} |")
        return "\n".join(out) + "\n"


def _code_commits(repo: Path, last: int | None, since: str | None = None,
                  tip: str = "HEAD", start: str | None = None) -> list[tuple[str, str | None]]:
    """(sha, first parent or None) of the newest non-merge commits touching code."""
    args = ["log", "--no-merges", "--format=%H %P"]
    if since:
        args.append(f"--since={since} 00:00:00" if _DATE_ONLY.fullmatch(since) else f"--since={since}")
    if start:
        args.append(f"{start}..{tip}")
    else:
        args.append(tip)
    out = gitread._git(repo, *args)
    found: list[tuple[str, str | None]] = []
    for line in textio.decode_outside(out).splitlines():
        if last is not None and len(found) >= last:
            break
        parts = line.split()
        sha, parent = parts[0], (parts[1] if len(parts) > 1 else None)
        if parent is None:
            files = gitread._git(repo, "ls-tree", "-r", "--name-only", "-z", sha).split(b"\0")
        else:
            files = gitread._git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r",
                                 "-z", "--no-renames", parent, sha).split(b"\0")
        if any(is_code(textio.decode_outside(f)) for f in files if f):
            found.append((sha, parent))
    return found


def _changed_code(repo: Path, sha: str, parent: str) -> list[str]:
    head_entries = gitread.ls_tree(repo, sha)
    tree = _regular(head_entries)
    return [p for p in changed_paths(gitread.ls_tree(repo, parent), head_entries)
            if p in tree and is_code(p)]


def _parts_text(repo: Path, sha: str, parent: str, changed: list[str]) -> str:
    from rco.core.pack import pack
    p = pack(repo, sha, changed, fit_to_imports=False, as_if_head=True, base=parent)
    parts = pack_to_obj(p)["parts"]
    return textio.decode_outside(canon.canonical_json(parts) + b"\n")


def _ctags_bin() -> str:
    from shutil import which
    for name in ("ctags", "universal-ctags"):
        path = which(name)
        if path:
            return path
    raise UsageError(INSTALL_CTAGS)


def _grep_text(repo: Path, sha: str, changed: list[str]) -> str:
    tree = _regular(gitread.ls_tree(repo, sha))
    have = [p for p in changed if p in tree]
    if not have:
        return ""
    from rco.core.sources import Sources
    # the bytes go to ctags as they are, so they are read through Sources (the reader's
    # lazy bytes), not kept as a view: raw text is never stored (card 1594 step 5)
    raw = Sources(repo, [e for e in gitread.ls_tree(repo, sha) if e.path in tree and tree[e.path] == e.blob])
    raw.fetch(have)
    ctags = _ctags_bin()
    with tempfile.TemporaryDirectory(prefix="rco-baseline-") as tmp:
        root = Path(tmp)
        paths: list[str] = []
        for p in have:
            dest = root / p
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw[p])
            paths.append(p)
        cx = textio.run_outside([ctags, "-x", *paths], cwd=root)
        if cx.returncode != 0 and not cx.stdout:
            err = textio.decode_outside(cx.stderr or b"").strip() or f"ctags exited {cx.returncode}"
            raise UsageError(f"ctags -x failed: {err}")
        names: list[str] = []
        seen: set[str] = set()
        for line in textio.decode_outside(cx.stdout).splitlines():
            name = line.split(None, 1)[0] if line.strip() else ""
            if name and name not in seen:
                seen.add(name)
                names.append(name)
        grep_out = ""
        if names:
            tags = root / ".rco-tag-names"
            textio.Output.write_file(tags, "\n".join(names) + "\n")
            gx = textio.run_outside(
                ["grep", "-n", "-H", "-F", "-f", str(tags), "--", *paths],
                cwd=root,
            )
            # grep exits 1 when there are no matches; that is not an error
            if gx.returncode not in (0, 1):
                err = textio.decode_outside(gx.stderr or b"").strip() or f"grep exited {gx.returncode}"
                raise UsageError(f"grep failed: {err}")
            grep_out = textio.decode_outside(gx.stdout)
        return textio.decode_outside(cx.stdout) + grep_out


def _one(repo: Path, sha: str, parent: str, method: str,
         count: Callable[[str], int]) -> dict | None:
    changed = _changed_code(repo, sha, parent)
    if not changed:
        return None
    text = (_grep_text(repo, sha, changed) if method == METHOD_GREP
            else _parts_text(repo, sha, parent, changed))
    return {"sha": sha, "files": len(changed), "tokens": count(text)}


def _slug_from_url(url: str) -> str | None:
    url = url.strip()
    if url.endswith(".git"):
        url = url[:-4]
    if url.startswith("git@"):
        _, _, rest = url.partition(":")
        return rest if re.fullmatch(r"[^/]+/[^/]+", rest) else None
    parsed = urlparse(url)
    if parsed.scheme in ("http", "https", "ssh") and parsed.path:
        host = (parsed.hostname or "").lower()
        if host == "github.com" or host.endswith(".github.com"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) >= 2:
                return "/".join(parts[:2])
    return None


def _github_slug(repo: Path) -> str | None:
    env = os.environ.get("GITHUB_REPOSITORY")
    if env and re.fullmatch(r"[^/]+/[^/]+", env.strip()):
        return env.strip()
    try:
        raw = textio.decode_outside(gitread._git(repo, "remote", "get-url", "origin")).strip()
    except Exception:
        return None
    return _slug_from_url(raw)


def _pr_from_api(slug: str, pr: int, token: str | None) -> tuple[str, str]:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{slug}/pulls/{int(pr)}",
        headers={
            "accept".capitalize(): "application/vnd.github+json",
            "User-Agent": "rco",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise UsageError(f"pull request {pr} at {slug}: HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise UsageError(f"pull request {pr}: {e.reason}") from None
    try:
        return str(data["base"]["sha"]), str(data["head"]["sha"])
    except (KeyError, TypeError):
        raise UsageError(f"pull request {pr} at {slug}: missing base or head sha") from None


def _pr_from_gh(pr: int) -> tuple[str, str] | None:
    from shutil import which
    if not which("gh"):
        return None
    proc = textio.run_outside(
        ["gh", "pr", "view", str(pr), "--json", "baseRefOid,headRefOid"],
    )
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(proc.stdout)
        return str(data["baseRefOid"]), str(data["headRefOid"])
    except (ValueError, KeyError, TypeError):
        return None


def pr_base_head(repo: Path, pr: int) -> tuple[str, str]:
    """base and head shas of pull request pr (env, then the GitHub API, then gh)."""
    if pr < 1:
        raise UsageError("--pr must be at least 1")
    if os.environ.get("PR_NUMBER") == str(pr):
        base, head = os.environ.get("PR_BASE"), os.environ.get("PR_HEAD")
        if base and head:
            return base, head
    slug = _github_slug(repo)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if slug:
        try:
            return _pr_from_api(slug, pr, token)
        except UsageError:
            pair = _pr_from_gh(pr)
            if pair:
                return pair
            raise
    pair = _pr_from_gh(pr)
    if pair:
        return pair
    raise UsageError(
        f"cannot resolve pull request {pr}: set PR_BASE and PR_HEAD "
        "(and PR_NUMBER), or a GitHub origin / GITHUB_REPOSITORY"
    )


def _ensure_sha(repo: Path, sha: str, label: str) -> str:
    try:
        return gitread.resolve(repo, sha)
    except Exception:
        pass
    try:
        gitread._git(repo, "fetch", "--depth=1", "origin", sha)
        return gitread.resolve(repo, sha)
    except Exception:
        raise UsageError(f"{label} {sha} is not in this repo") from None


def _merge_base(repo: Path, base: str, head: str) -> str:
    try:
        return textio.decode_outside(gitread._git(repo, "merge-base", base, head)).strip()
    except Exception:
        raise UsageError(f"no merge-base for {base[:7]} and {head[:7]}") from None


def baseline(repo: Path, last: int | None, max_files: int,
             count: Callable[[str], int], tokenizer: str = "estimate chars/4",
             since: str | None = None, use_memo: bool = True,
             method: str = METHOD_RCO, pr: int | None = None) -> BaselineReport:
    if pr is not None and (last is not None or since):
        raise UsageError("--pr cannot be combined with --last or --since")
    if last is None and not since and pr is None:
        raise UsageError("give --last, --since or --pr")
    if last is not None and last < 1:
        raise UsageError("--last must be at least 1")
    if max_files < 1:
        raise UsageError("--max-files must be at least 1")
    if method not in (METHOD_RCO, METHOD_GREP):
        raise UsageError("method must be rco or grep")
    if not gitread.has_commit(repo):
        raise UsageError("no commits to estimate")
    head = gitread.resolve(repo, "HEAD")
    start = None
    tip = "HEAD"
    base_sha = head_sha = None
    if pr is not None:
        base_ref, head_ref = pr_base_head(repo, pr)
        base_sha = _ensure_sha(repo, base_ref, "pr base")
        head_sha = _ensure_sha(repo, head_ref, "pr head")
        start = _merge_base(repo, base_sha, head_sha)
        tip = head_sha
        head = head_sha
    commits, skipped = [], 0
    run_scope = memo.scope() if use_memo else _no_scope()
    with timed("baseline"), run_scope:
        for sha, parent in _code_commits(repo, last, since, tip=tip, start=start):
            if parent is None:
                skipped += 1
                continue
            n_changed = sum(1 for p in changed_paths(gitread.ls_tree(repo, parent),
                                                     gitread.ls_tree(repo, sha)) if is_code(p))
            if n_changed > max_files:
                skipped += 1
                continue
            row = _one(repo, sha, parent, method, count)
            if row is None:
                skipped += 1
                continue
            commits.append(row)
    if not commits:
        where = (f"pull request {pr}" if pr is not None
                 else (f"the last {last}" if last else "commits since " + str(since)))
        raise UsageError(f"no code commit to estimate in {where} "
                         f"({skipped} skipped: root or shallow-clone boundary commits, or over --max-files)")
    is_est = tokenizer.startswith("estimate")
    toks = [c["tokens"] for c in commits]
    summary = {
        "n": len(commits),
        "median_tokens": _median(toks),
        "median_files": _median([c["files"] for c in commits]),
        "total_tokens": sum(toks),
    }
    obj: dict = {
        "schema": SCHEMA,
        "rco_version": __version__,
        "method": method,
        "head": head,
        "since": since,
        "tokenizer": "chars/4 (estimate)" if is_est else tokenizer,
        "tokenizer_is_estimate": is_est,
        "assumptions": assumptions(method, tokenizer, is_est),
        "skipped": skipped,
        "commits": commits,
        "summary": summary,
    }
    if pr is not None:
        obj["pr"] = pr
        obj["base_sha"] = base_sha
        obj["head_sha"] = head_sha
    return BaselineReport(obj)
