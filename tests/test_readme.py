"""The README stays a product page: short, and it names only commands that exist.

The spec lives in docs/design/ and the per-command detail in docs/commands.md. This keeps
the README from growing back into a spec, and from promising a command `rco --help` lacks.
"""
import re
from pathlib import Path

from rco import cli

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
MAX_LINES = 150


def _commands(capsys) -> set[str]:
    assert cli.main(["--help"]) == 0
    usage = capsys.readouterr().out.split("positional arguments:", 1)[0]
    return set(re.search(r"\{([a-z,-]+)\}", usage).group(1).split(","))


def test_readme_is_under_the_line_cap():
    n = len(README.read_text(encoding="utf-8").splitlines())
    assert n <= MAX_LINES, f"README.md has {n} lines, over {MAX_LINES}: move detail to docs/"


# Card 1393 writes the docs ahead of the command cards. Drop a name from these sets as its
# card lands: tests (1400) and verify (1402) are not in the CLI yet; the rest are still in
# the CLI until 1398, 1399, 1400, 1402 and 1403 remove them.
_PENDING_NEW = frozenset({"tests", "verify"})
_PENDING_GONE = frozenset({"affected", "live", "update", "pin", "drift", "check", "metrics"})


def test_every_rco_command_the_readme_names_exists(capsys):
    text = README.read_text(encoding="utf-8")
    real = _commands(capsys)
    named = set(re.findall(r"`rco ([a-z-]+)\b", text))
    assert named, "the README names no command"
    missing = sorted(named - real - _PENDING_NEW)
    assert not missing, f"README names commands the CLI does not have: {missing}"


def test_the_readme_command_table_lists_every_command(capsys):
    text = README.read_text(encoding="utf-8")
    table = text.split("## Commands", 1)[1].split("\n## ", 1)[0]
    listed = set(re.findall(r"^\| `rco ([a-z-]+)` \|", table, re.M))
    assert listed - _PENDING_NEW == _commands(capsys) - _PENDING_GONE, (
        "the README command table and `rco --help` differ (beyond the cards 1393 runs ahead of)")


def _slug(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.replace("`", "").strip().lower()).replace(" ", "-")


def _anchors(path: Path) -> set[str]:
    out, fence = set(), False
    for ln in path.read_text(encoding="utf-8").splitlines():
        fence ^= ln.startswith("```")
        m = None if fence else re.match(r"#{1,6} (.*)", ln)
        if m:
            out.add(_slug(m.group(1)))
    return out


def test_relative_links_in_the_readme_and_its_moved_docs_resolve():
    docs = [README, ROOT / "docs" / "commands.md", ROOT / "docs" / "architecture.md",
            ROOT / "docs" / "support-matrix.md", ROOT / "docs" / "baseline" / "v0.1.8-compare.md", ROOT / "docs" / "baseline" / "main-8730f35-compare.md",
            *sorted((ROOT / "docs" / "design").glob("*.md"))]
    bad = []
    for doc in docs:
        fence = False
        for n, ln in enumerate(doc.read_text(encoding="utf-8").splitlines(), 1):
            fence ^= ln.startswith("```")
            if fence:
                continue
            for url in re.findall(r"\]\(([^)\s]+)\)", ln):
                if url.startswith(("http", "mailto:")):
                    continue
                target, _, frag = url.partition("#")
                path = (doc.parent / target).resolve() if target else doc
                if not path.exists() or (frag and path.suffix == ".md" and frag not in _anchors(path)):
                    bad.append(f"{doc.relative_to(ROOT)}:{n} {url}")
    assert not bad, "broken links: " + "; ".join(bad)
