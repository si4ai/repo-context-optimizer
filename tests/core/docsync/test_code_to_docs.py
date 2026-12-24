"""Code -> Docs: suggested_doc hints for undocumented contracts and modules (card 1611)."""
from __future__ import annotations

import json

from rco import cli
from rco.core import fixture


def test_doc_sync_suggested_doc_for_code_to_docs(tmp_path, capsys):
    root, _sha = fixture.make_repo(tmp_path / "sugrepo", {
        "pkg/__init__.py": "",
        "pkg/cli.py": (
            "import argparse\n"
            "def main():\n"
            "    p = argparse.ArgumentParser(prog='tool')\n"
            "    sub = p.add_subparsers()\n"
            "    r = sub.add_parser('run')\n"
            "    r.add_argument('--known', action='store_true')\n"
            "    r.add_argument('--new-flag', action='store_true')\n"
            "    return p.parse_args()\n"
        ),
        "pkg/sub/__init__.py": "",
        "pkg/sub/worker.py": "def start_worker():\n    return 1\n",
        "README.md": "# Tool\n\nOverview.\n",
        "docs/commands.md": "# Commands\n\nUse `tool run --known`.\n",
        "docs/architecture.md": "# Architecture\n\nCore layout.\n",
    })

    rc = cli.main(["map", "--repo", str(root), "--doc-sync", "--format", "json"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)

    cli_items = {d["name"]: d["suggested_doc"] for d in data["code_to_docs"]["trees"]["cli"]}
    assert cli_items["tool run --new-flag"] == "docs/commands.md"

    undoc_mods = {d["id"]: d["suggested_doc"]
                  for d in data["code_to_docs"]["forest"]["undocumented_modules"]}
    assert undoc_mods["pkg/sub"] == "docs/architecture.md"

    # Markdown output includes -> update `<doc>`
    rc = cli.main(["map", "--repo", str(root), "--doc-sync"])
    assert rc == 0
    md = capsys.readouterr().out
    assert "-> update `docs/commands.md`" in md
    assert "-> update `docs/architecture.md`" in md
