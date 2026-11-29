"""The README stays a product page: short, and it names only commands that exist.

The spec lives in docs/design/ and the per-command detail in docs/commands.md. This keeps
the README from growing back into a spec, and from promising a command `rco --help` lacks.
"""
import re
from pathlib import Path

from rco import cli
from rco.init import AGENT_BLOCK

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
MAX_LINES = 150


def _commands(capsys) -> set[str]:
    assert cli.main(["--help"]) == 0
    usage = capsys.readouterr().out.split("positional arguments:", 1)[0]
    return set(re.search(r"\{([a-z,]+)\}", usage).group(1).split(","))


def test_readme_is_under_the_line_cap():
    n = len(README.read_text(encoding="utf-8").splitlines())
    assert n <= MAX_LINES, f"README.md has {n} lines, over {MAX_LINES}: move detail to docs/"


def test_every_rco_command_the_readme_names_exists(capsys):
    text = README.read_text(encoding="utf-8")
    real = _commands(capsys)
    named = set(re.findall(r"`rco ([a-z]+)\b", text))
    assert named, "the README names no command"
    missing = sorted(named - real)
    assert not missing, f"README names commands the CLI does not have: {missing}"


def test_the_readme_command_table_lists_every_command(capsys):
    text = README.read_text(encoding="utf-8")
    table = text.split("## Commands", 1)[1].split("\n## ", 1)[0]
    listed = set(re.findall(r"^\| `rco ([a-z]+)` \|", table, re.M))
    assert listed == _commands(capsys), "the README command table and `rco --help` differ"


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


# The README agent section is the AGENT_BLOCK that `rco init --agents` writes (letter 7429).
HEADING = "### If you are an agent\n\n"


def test_readme_agent_section_is_agent_block():
    text = README.read_text(encoding="utf-8")
    assert text.count(HEADING) == 1
    body = text.split(HEADING, 1)[1]
    assert body.startswith(AGENT_BLOCK), "README agent section differs from rco.init.AGENT_BLOCK"
    assert body[len(AGENT_BLOCK):].startswith("\n## "), "README agent section has text after AGENT_BLOCK"


def test_agent_block_names_rco_affected():
    assert ("- Before you run tests, run `rco affected BASE HEAD` and run the tests it names. "
            "If it names none, run no local tests; CI runs the jobs the path map selects.\n") in AGENT_BLOCK
