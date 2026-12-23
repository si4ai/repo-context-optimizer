#!/usr/bin/env python3
"""Scan open-source repositories for high-signal curation candidates.

Targets the starved / zero-F1 concept classes using RCO 0.3.10 language-agnostic
facts (symbols, signatures, docstrings, external imports, decorators, path tokens)
with strict anti-leakage, license filtering, and per-repo diversity caps.

Zero LLM tokens required. Outputs:
  - <out-dir>/candidates.jsonl  (structured queue for curation / self-improvement loop)
  - <out-dir>/candidates_review.md (compact human-reviewable summary grouped by concept)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

# Permissive SPDX license IDs allowed for curation mining.
PERMISSIVE_LICENSES = {
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "0BSD",
    "Unlicense",
    "MPL-2.0",
}

# Supported code extensions (mirrors RCO's multi-language backends).
CODE_EXTS = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".jsx": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".cs": "csharp",
    ".swift": "swift",
    ".rb": "ruby",
    ".php": "php",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".hpp": "cpp",
}

SKIP_DIR_PARTS = {
    ".git",
    "node_modules",
    "vendor",
    "third_party",
    "dist",
    "build",
    "target",
    "__pycache__",
    ".venv",
    "venv",
    "fixtures",
    "testdata",
    "examples",
    "benchmarks",
    "migrations",
    "generated",
    "gen",
}

TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|spec|__tests__)/|(_test\.|\.test\.|\.spec\.|test_[^/]+\.py$)",
    re.IGNORECASE,
)

# Default 17 starved / zero-F1 target concepts from Phase 2 and v0.3.10 benchmarks.
# Each entry defines path/symbol/body regexes that indicate genuine structural
# implementation (not just a passing comment mention).
CONCEPT_SIGNALS: dict[str, dict[str, list[str]]] = {
    "parse.lexer": {
        "path": [r"lex(er|ing)?", r"tokeniz(er|e)", r"scanner"],
        "sym": [r"\b(next_token|scan_token|tokenize|lex|TokenKind|TokenType|Lexer|Scanner)\b"],
        "body": [r"\b(EOF|peek|advance|consume|whitespace|regex|token_stream)\b"],
    },
    "parse.codegen": {
        "path": [r"codegen", r"emit(ter)?", r"generator", r"transpil"],
        "sym": [r"\b(CodeGen|CodeGenerator|Emitter|emit_|generate_code|render_ast|write_code)\b"],
        "body": [r"\b(indent|emit|write_line|ast|ir|bytecode|instruction)\b"],
    },
    "pattern.visitor": {
        "path": [r"visitor", r"walk(er)?", r"travers(e|al)"],
        "sym": [r"\b(Visitor|NodeVisitor|TreeWalker|visit_[a-zA-Z0-9_]+|generic_visit|accept)\b"],
        "body": [r"\b(visit_|accept\(|dispatch|children|enter_|leave_)\b"],
    },
    "pattern.decorator": {
        "path": [r"decorat(or|e)", r"wrapper", r"middleware"],
        "sym": [r"\b(Decorator|Wrapper|wraps|decorate|with_[a-zA-Z0-9_]+)\b"],
        "body": [r"\b(functools\.wraps|__wrapped__|def wrapper|return wrapper|delegate|inner)\b"],
    },
    "pattern.factory": {
        "path": [r"factor(y|ies)", r"builder", r"creator"],
        "sym": [r"\b([A-Za-z0-9_]*Factory|create_[a-zA-Z0-9_]+|make_[a-zA-Z0-9_]+|from_config)\b"],
        "body": [r"\b(registry|register|instantiate|create|build|cls\()\b"],
    },
    "pattern.strategy": {
        "path": [r"strateg(y|ies)", r"polic(y|ies)", r"algorithm"],
        "sym": [r"\b([A-Za-z0-9_]*Strategy|[A-Za-z0-9_]*Policy|select_strategy|set_strategy)\b"],
        "body": [r"\b(strategy|policy|execute|apply|fallback|selectable)\b"],
    },
    "pattern.chain": {
        "path": [r"chain", r"middleware", r"interceptor", r"pipeline"],
        "sym": [r"\b(Chain|Middleware|Interceptor|next_handler|call_next|set_next|handle_next)\b"],
        "body": [r"\b(next\(|call_next|next_handler|successor|chain|proceed)\b"],
    },
    "arch.mvc": {
        "path": [r"(^|/)(controllers?|views?|presenters?|models?)/"],
        "sym": [r"\b([A-Za-z0-9_]*Controller|[A-Za-z0-9_]*Presenter|[A-Za-z0-9_]*ViewModel)\b"],
        "body": [r"\b(render|template|view|controller|action|route|model)\b"],
    },
    "ood.inheritance": {
        "path": [r"base", r"abstract", r"mixin", r"subclass"],
        "sym": [r"\b(Base[A-Z][A-Za-z0-9_]*|Abstract[A-Z][A-Za-z0-9_]*|[A-Za-z0-9_]*Mixin)\b"],
        "body": [r"\b(super\(\)|@abstractmethod|ABC|extends |override |virtual |protected )\b"],
    },
    "ood.interface": {
        "path": [r"interface", r"protocol", r"trait", r"contract", r"ports?"],
        "sym": [r"\b(interface [A-Z]|trait [A-Z]|protocol [A-Z]|class [A-Z][A-Za-z0-9_]*\(Protocol\))\b"],
        "body": [r"\b(Protocol|@runtime_checkable|implements |interface |trait |abstract )\b"],
    },
    "ood.value_object": {
        "path": [r"value_?object", r"types?", r"models?", r"dto", r"schema", r"entity"],
        "sym": [r"\b(dataclass\(frozen=True\)|NamedTuple|record [A-Z]|readonly struct|@Value)\b"],
        "body": [r"\b(frozen=True|__eq__|__hash__|equals\(|hashCode\(|immutable|readonly)\b"],
    },
    "net.transport": {
        "path": [r"transport", r"socket", r"frame|framing", r"wire", r"tls|ssl", r"conn(ection)?"],
        "sym": [r"\b(Transport|Socket|Frame|Codec|ConnectionPool|handshake|send_frame|recv_frame)\b"],
        "body": [r"\b(socket|AF_INET|SOCK_STREAM|tls|ssl|keepalive|framing|buffer|read_exact)\b"],
    },
    "net.server": {
        "path": [r"server", r"listener", r"daemon", r"serve"],
        "sym": [r"\b(Server|Listener|serve_forever|listen_and_serve|start_server|bind_socket)\b"],
        "body": [r"\b(bind\(|listen\(|accept\(|shutdown|graceful|port|host|serve)\b"],
    },
    "net.client": {
        "path": [r"client", r"session", r"requester", r"fetcher"],
        "sym": [r"\b([A-Za-z0-9_]*Client|AsyncClient|HttpClient|send_request|request\()\b"],
        "body": [r"\b(base_url|timeout|retry|headers|session|backoff|pool|endpoint)\b"],
    },
    "net.http": {
        "path": [r"http", r"rest", r"router", r"endpoint", r"webhook"],
        "sym": [r"\b(HttpRequest|HttpResponse|Router|StatusCode|parse_headers|content_type)\b"],
        "body": [r"\b(GET|POST|PUT|DELETE|PATCH|Authorization|Content-Type|status_code|200|404)\b"],
    },
    "layer.api": {
        "path": [r"(^|/)api/", r"endpoints?", r"routes?", r"handlers?", r"graphql", r"grpc"],
        "sym": [r"\b(APIRouter|Blueprint|Endpoint|Handler|@app\.(get|post|put|delete)|@router\.)\b"],
        "body": [r"\b(request|response|status|json|schema|endpoint|route|payload)\b"],
    },
    "layer.ui": {
        "path": [r"(^|/)(ui|components?|widgets?|screens?|pages?|views?)/"],
        "sym": [r"\b(Component|Widget|View|render\(|useState|useEffect|createElement|Canvas)\b"],
        "body": [r"\b(props|state|render|layout|onClick|DOM|HTML|CSS|aria-)\b"],
    },
}

DEFAULT_GITHUB_QUERIES: dict[str, list[str]] = {
    "python": ["language:python stars:200..5000 archived:false"],
    "typescript": ["language:typescript stars:200..5000 archived:false"],
    "go": ["language:go stars:200..5000 archived:false"],
    "rust": ["language:rust stars:200..5000 archived:false"],
    "java": ["language:java stars:200..5000 archived:false"],
    "csharp": ["language:csharp stars:200..5000 archived:false"],
}


@dataclass
class Candidate:
    repo: str
    license_id: str
    path: str
    lang: str
    lines: int
    concept: str
    score: float
    signals: list[str]
    externals: list[str]
    decorators: list[str]
    symbols: list[str]
    snippet: str


def _try_rco_facts(repo_root: Path, rel_path: str, raw: bytes) -> tuple[list[str], list[str], list[str]]:
    """Use RCO 0.3.10 facts extractor when importable; fall back gracefully."""
    symbols: list[str] = []
    decorators: list[str] = []
    externals: list[str] = []
    try:
        from rco.lang.engine import extract_file_facts  # type: ignore

        facts = extract_file_facts(rel_path, raw)
        if facts is not None:
            for node in getattr(facts, "nodes", []) or []:
                name = getattr(node, "name", "")
                sig = getattr(node, "sig", "") or ""
                if name:
                    symbols.append(f"{name}{sig}"[:100])
                attrs = getattr(node, "attrs", None) or {}
                for dec in attrs.get("decorators", []) or []:
                    decorators.append(str(dec))
    except Exception:
        pass
    try:
        from rco.core.externals import extract_externals  # type: ignore

        exts = extract_externals(rel_path, raw)
        if exts:
            externals = sorted({str(x) for x in exts})[:20]
    except Exception:
        pass
    return symbols[:15], sorted(set(decorators))[:15], externals


def _score_file(
    rel_path: str,
    text: str,
    symbols: list[str],
    decorators: list[str],
    targets: list[str],
) -> list[tuple[str, float, list[str]]]:
    sym_blob = "\n".join(symbols + decorators)
    head_text = text[:12000]
    hits: list[tuple[str, float, list[str]]] = []
    for concept in targets:
        spec = CONCEPT_SIGNALS.get(concept)
        if not spec:
            continue
        score = 0.0
        matched: list[str] = []
        for pat in spec.get("path", []):
            if re.search(pat, rel_path, re.IGNORECASE):
                score += 2.0
                matched.append(f"path:{pat}")
                break
        sym_hits = 0
        for pat in spec.get("sym", []):
            m = re.search(pat, sym_blob or head_text)
            if m:
                sym_hits += 1
                score += 3.0
                matched.append(f"sym:{m.group(0)[:40]}")
        body_hits = 0
        for pat in spec.get("body", []):
            matches = re.findall(pat, head_text)
            if matches:
                body_hits += min(len(matches), 4)
                score += 0.6 * min(len(matches), 4)
                matched.append(f"body:{pat}x{len(matches)}")
        # Require structural evidence (not just a single weak keyword hit).
        if score >= 3.6 and (sym_hits >= 1 or (score >= 4.4 and body_hits >= 2)):
            hits.append((concept, round(score, 2), matched[:6]))
    hits.sort(key=lambda x: x[1], reverse=True)
    return hits


def scan_local_repo(
    repo_dir: Path,
    repo_name: str,
    license_id: str,
    targets: list[str],
    min_lines: int,
    max_lines: int,
    max_per_repo_concept: int,
) -> list[Candidate]:
    per_concept: dict[str, list[Candidate]] = defaultdict(list)
    for root, dirs, files in os.walk(repo_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIR_PARTS and not d.startswith(".")]
        for fname in files:
            ext = Path(fname).suffix.lower()
            lang = CODE_EXTS.get(ext)
            if not lang:
                continue
            fpath = Path(root) / fname
            rel_path = fpath.relative_to(repo_dir).as_posix()
            if TEST_PATH_RE.search(rel_path):
                continue
            try:
                raw = fpath.read_bytes()
            except OSError:
                continue
            if len(raw) > 200_000 or b"\x00" in raw[:4096]:
                continue
            text = raw.decode("utf-8", errors="ignore")
            lines = text.count("\n") + 1
            if lines < min_lines or lines > max_lines:
                continue
            symbols, decorators, externals = _try_rco_facts(repo_dir, rel_path, raw)
            scored = _score_file(rel_path, text, symbols, decorators, targets)
            if not scored:
                continue
            snippet_lines = [ln.rstrip() for ln in text.splitlines()[:25]]
            snippet = "\n".join(snippet_lines)[:900]
            # Keep top 2 concepts per file so multi-label files are visible without spamming.
            for concept, score, signals in scored[:2]:
                per_concept[concept].append(
                    Candidate(
                        repo=repo_name,
                        license_id=license_id,
                        path=rel_path,
                        lang=lang,
                        lines=lines,
                        concept=concept,
                        score=score,
                        signals=signals,
                        externals=externals,
                        decorators=decorators,
                        symbols=symbols,
                        snippet=snippet,
                    )
                )
    out: list[Candidate] = []
    for concept, items in per_concept.items():
        items.sort(key=lambda c: c.score, reverse=True)
        out.extend(items[:max_per_repo_concept])
    return out


def discover_github_repos(
    languages: list[str],
    per_lang: int,
    exclude_repos: set[str],
    exclude_owners: set[str],
) -> list[tuple[str, str, str]]:
    """Use gh CLI to discover permissive OSS repos without hitting held-out owners."""
    found: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for lang in languages:
        queries = DEFAULT_GITHUB_QUERIES.get(lang, [f"language:{lang} stars:200..5000 archived:false"])
        for q in queries:
            cmd = [
                "gh",
                "api",
                "-X",
                "GET",
                "search/repositories",
                "-f",
                f"q={q}",
                "-f",
                "sort=stars",
                "-f",
                f"per_page={min(per_lang * 3, 50)}",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0:
                print(f"[warn] gh search failed for {lang}: {res.stderr.strip()[:200]}", file=sys.stderr)
                continue
            data = json.loads(res.stdout)
            added = 0
            for item in data.get("items", []):
                full_name = item.get("full_name", "")
                owner = full_name.split("/")[0].lower() if "/" in full_name else ""
                lic = ((item.get("license") or {}).get("spdx_id") or "").strip()
                if not full_name or full_name.lower() in seen:
                    continue
                if full_name.lower() in exclude_repos or owner in exclude_owners:
                    continue
                if lic not in PERMISSIVE_LICENSES:
                    continue
                seen.add(full_name.lower())
                found.append((full_name, lic, item.get("clone_url", "")))
                added += 1
                if added >= per_lang:
                    break
    return found


def load_exclusions(path: Path | None) -> tuple[set[str], set[str]]:
    repos: set[str] = set()
    owners: set[str] = set()
    if not path or not path.exists():
        return repos, owners
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip().lower()
        if not s or s.startswith("#"):
            continue
        repos.add(s)
        if "/" in s:
            owners.add(s.split("/", 1)[0])
    return repos, owners


def write_outputs(out_dir: Path, candidates: list[Candidate], max_per_concept: int) -> dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    grouped: dict[str, list[Candidate]] = defaultdict(list)
    for c in candidates:
        grouped[c.concept].append(c)

    final_rows: list[Candidate] = []
    counts: dict[str, int] = {}
    for concept in sorted(grouped):
        items = sorted(grouped[concept], key=lambda c: (-c.score, c.repo, c.path))[:max_per_concept]
        counts[concept] = len(items)
        final_rows.extend(items)

    jsonl_path = out_dir / "candidates.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for c in final_rows:
            fh.write(
                json.dumps(
                    {
                        "concept": c.concept,
                        "score": c.score,
                        "repo": c.repo,
                        "license": c.license_id,
                        "path": c.path,
                        "lang": c.lang,
                        "lines": c.lines,
                        "signals": c.signals,
                        "externals": c.externals,
                        "decorators": c.decorators,
                        "symbols": c.symbols,
                        "snippet": c.snippet,
                    },
                    ensure_ascii=True,
                )
                + "\n"
            )

    md_lines = [
        "# Curated Candidate Queue",
        "",
        f"Total candidates: {len(final_rows)} across {len(counts)} target concepts.",
        "",
        "| Concept | Candidates | Languages | Top Repos |",
        "|---|---:|---|---|",
    ]
    for concept in sorted(counts):
        items = [c for c in final_rows if c.concept == concept]
        langs = ", ".join(sorted({c.lang for c in items}))
        repos = ", ".join(sorted({c.repo for c in items})[:5])
        md_lines.append(f"| `{concept}` | {len(items)} | {langs} | {repos} |")

    for concept in sorted(counts):
        md_lines.append("")
        md_lines.append(f"## `{concept}`")
        md_lines.append("")
        items = [c for c in final_rows if c.concept == concept]
        for idx, c in enumerate(items[:10], 1):
            sig_str = ", ".join(c.signals[:4])
            md_lines.append(
                f"{idx}. `{c.repo}:{c.path}` ({c.lang}, {c.lines}L, score={c.score}, {c.license_id}) -- {sig_str}"
            )

    (out_dir / "candidates_review.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return counts


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Scan OSS repos for starved concept-classifier curation candidates.")
    p.add_argument("--repos", nargs="*", default=[], help="Local repository directories to scan.")
    p.add_argument("--github-search", action="store_true", help="Discover and shallow-clone permissive repos via gh CLI.")
    p.add_argument(
        "--languages",
        default="python,typescript,go,rust,java,csharp",
        help="Comma-separated languages for --github-search.",
    )
    p.add_argument("--repos-per-lang", type=int, default=5, help="Max GitHub repos to clone per language.")
    p.add_argument(
        "--concepts",
        default="",
        help="Comma-separated concept IDs (default: all 17 starved/zero-F1 targets).",
    )
    p.add_argument("--exclude-file", type=Path, default=None, help="File of owner/repo lines to exclude (anti-leakage).")
    p.add_argument("--min-lines", type=int, default=20, help="Skip tiny stub files below this line count.")
    p.add_argument("--max-lines", type=int, default=700, help="Skip huge monolith files above this line count.")
    p.add_argument("--max-per-repo", type=int, default=3, help="Max candidates per (repo, concept) for diversity.")
    p.add_argument("--max-per-concept", type=int, default=30, help="Max total candidates kept per concept.")
    p.add_argument("--out-dir", type=Path, required=True, help="Output directory for candidates.jsonl and review markdown.")
    return p.parse_args(list(argv) if argv is not None else None)


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(argv)
    targets = [c.strip() for c in args.concepts.split(",") if c.strip()] or sorted(CONCEPT_SIGNALS)
    exclude_repos, exclude_owners = load_exclusions(args.exclude_file)
    all_candidates: list[Candidate] = []

    for r in args.repos:
        rpath = Path(r).resolve()
        if not rpath.is_dir():
            print(f"[warn] skipping missing dir: {rpath}", file=sys.stderr)
            continue
        all_candidates.extend(
            scan_local_repo(
                rpath,
                repo_name=rpath.name,
                license_id="LOCAL",
                targets=targets,
                min_lines=args.min_lines,
                max_lines=args.max_lines,
                max_per_repo_concept=args.max_per_repo,
            )
        )

    if args.github_search:
        langs = [x.strip().lower() for x in args.languages.split(",") if x.strip()]
        gh_repos = discover_github_repos(langs, args.repos_per_lang, exclude_repos, exclude_owners)
        print(f"Discovered {len(gh_repos)} permissive repos via GitHub search.")
        with tempfile.TemporaryDirectory(prefix="rco-curate-scan-") as tmp:
            for full_name, lic, clone_url in gh_repos:
                dest = Path(tmp) / full_name.replace("/", "__")
                res = subprocess.run(
                    ["git", "clone", "--depth", "1", "--quiet", clone_url, str(dest)],
                    capture_output=True,
                    text=True,
                )
                if res.returncode != 0:
                    print(f"[warn] clone failed for {full_name}", file=sys.stderr)
                    continue
                all_candidates.extend(
                    scan_local_repo(
                        dest,
                        repo_name=full_name,
                        license_id=lic,
                        targets=targets,
                        min_lines=args.min_lines,
                        max_lines=args.max_lines,
                        max_per_repo_concept=args.max_per_repo,
                    )
                )

    counts = write_outputs(args.out_dir, all_candidates, args.max_per_concept)
    print(json.dumps({"out_dir": str(args.out_dir), "concepts_hit": len(counts), "counts": counts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
