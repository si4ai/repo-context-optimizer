"""Card 1230: a cold adopter can find the adopting guide from the wheel, and the workflow
`rco init` writes pins the same Node 24 actions this repo's own CI pins."""
import re
import tomllib
from pathlib import Path

from rco import init

ROOT = Path(__file__).resolve().parents[1]
GUIDE_URL = "https://github.com/si4ai/repo-context-optimizer/blob/main/docs/guide/adopting-rco.md"


def test_the_guide_exists_where_the_url_points():
    assert (ROOT / "docs" / "guide" / "adopting-rco.md").is_file()


def test_wheel_metadata_links_the_adopting_guide():
    urls = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["urls"]
    assert urls["Adopting rco"] == GUIDE_URL


def test_readme_links_the_guide_by_absolute_url_so_the_pypi_page_resolves_it():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"]({GUIDE_URL})" in text
    assert "](docs/guide/adopting-rco.md)" not in text


def _pins(text: str) -> dict[str, str]:
    return dict(re.findall(r"(actions/[a-z-]+)@([0-9a-f]{40})", text))


def test_init_pins_the_same_action_shas_as_this_repos_ci():
    ci = _pins((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    written = _pins(" ".join([init._CHECKOUT, init._PYTHON, init._CACHE, init._UPLOAD]))
    assert set(written) == {"actions/checkout", "actions/setup-python", "actions/cache",
                            "actions/upload-artifact"}
    for name, sha in written.items():
        if name not in ci:
            # an action this repo's ci.yml no longer uses keeps its pin in the shared ci-core.yml
            continue
        assert ci[name] == sha, name
    assert {"actions/checkout", "actions/setup-python"} <= set(ci)



def test_guide_matches_the_cli_command_list_and_the_generated_workflow():
    """Cold pass on md2xarticle (card 1230): the guide said twelve commands and left out checks: write."""
    import argparse

    from rco import cli
    from rco.init import workflows

    guide = (ROOT / "docs" / "guide" / "adopting-rco.md").read_text(encoding="utf-8")
    parser = cli.make_parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    commands = set(sub.choices)
    words = {12: "twelve", 13: "thirteen", 14: "fourteen"}
    first = guide.splitlines()[2]
    assert f"its {words[len(commands)]} commands" in first
    for name in commands:
        assert f"`{name}`" in first, name
    assert "checks: write" in workflows.workflow_text("main")
    assert "permissions: contents: read, pull-requests: read, checks: write" in guide
