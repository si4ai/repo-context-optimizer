"""The README agent section is the AGENT_BLOCK that `rco init --agents` writes (letter 7429)."""
from pathlib import Path

from rco.init import AGENT_BLOCK

README = Path(__file__).resolve().parents[1] / "README.md"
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
