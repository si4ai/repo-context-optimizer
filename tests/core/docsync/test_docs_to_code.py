"""Docs -> Code: dead CLI flags after arguments and qualified symbol mentions (card 1611)."""
from __future__ import annotations

import json

from rco import cli
from rco.core import fixture


def test_doc_sync_flags_after_args_and_qualified_symbols(tmp_path, capsys):
    root, _sha = fixture.make_repo(tmp_path / "symrepo", {
        "pkg/__init__.py": "",
        "pkg/cli.py": (
            "import argparse\n"
            "def main():\n"
            "    p = argparse.ArgumentParser(prog='tool')\n"
            "    sub = p.add_subparsers()\n"
            "    r = sub.add_parser('run')\n"
            "    r.add_argument('--real', action='store_true')\n"
            "    r.add_argument('--eta', action='store_true')\n"
            "    r.add_argument('--started', action='store_true')\n"
            "    return p.parse_args()\n"
        ),
        "pkg/engine.py": (
            "class EngineRunner:\n"
            "    def execute(self):\n"
            "        return 1\n"
            "    def _private_step(self):\n"
            "        return 2\n"
            "def compute_score():\n"
            "    return 42\n"
        ),
        "README.md": (
            "# Tool\n\n"
            "Known real flags: `tool run TARGET --real` and `tool run TARGET --eta/--started`.\n"
            "Dead flag after positional arg: `tool run TARGET --stale-flag`.\n"
            "Ignored placeholders: `tool <cmd> --any`, `tool ... --any`, `tool run --webhook-...`, `Tool wake`.\n"
            "Table pipe ignored: `tool run [--real\\|--eta]`.\n"
            "Dead symbols: `pkg.engine.removed_fn`, `engine.old_helper()`, `EngineRunner.legacy_run()`.\n"
            "Known valid/ignored symbols: `pkg.engine.compute_score`, `EngineRunner.execute`, "
            "`EngineRunner._private_step`, `json.loads()`.\n"
            "Placeholder paths ignored: `pkg/office-<fn>/`, `pkg/check_*.py`, `pkg/AREA.json`.\n\n"
            "```sh\n"
            "tool run TARGET --real  # comment mentioning --fake-in-comment\n"
            "```\n\n"
            "```json\n"
            "{\"tool\": \"not_a_subcmd\"}\n"
            "```\n\n"
            "```python\n"
            "EngineRunner.only_in_fence()\n"
            "```\n"
        ),
    })

    rc = cli.main(["map", "--repo", str(root), "--doc-sync", "--format", "json"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)

    dead_cli = {(d["name"], d["command"]) for d in data["docs_to_code"]["trees"]}
    assert ("--stale-flag", "tool run") in dead_cli
    assert ("--real", "tool run") not in dead_cli
    assert ("--eta", "tool run") not in dead_cli
    assert ("--started", "tool run") not in dead_cli
    assert ("--any", "tool") not in dead_cli
    assert ("--fake-in-comment", "tool run") not in dead_cli
    assert ("not_a_subcmd", "tool") not in dead_cli
    assert ("wake", "tool") not in dead_cli

    dead_syms = {(d["name"], d["owner"]) for d in data["docs_to_code"]["symbols"]}
    assert ("pkg.engine.removed_fn", "pkg.engine") in dead_syms
    assert ("engine.old_helper()", "pkg.engine") in dead_syms
    assert ("EngineRunner.legacy_run()", "EngineRunner") in dead_syms
    assert all("compute_score" not in n for n, _ in dead_syms)
    assert all("execute" not in n for n, _ in dead_syms)
    assert all("_private_step" not in n for n, _ in dead_syms)
    assert all("only_in_fence" not in n for n, _ in dead_syms)
    assert all("json.loads" not in n for n, _ in dead_syms)

    dead_forest = {d["name"] for d in data["docs_to_code"]["forest"]}
    assert "pkg/AREA.json" not in dead_forest
    assert all(not p.endswith(("-", "_")) for p in dead_forest)

def test_doc_sync_checks_class_member_references_in_any_spelling(tmp_path, capsys):
    root, _sha = fixture.make_repo(tmp_path / "memrepo", {
        "Shop.java": (
            b"public class Shop {\n"
            b"    public void restock_all() {}\n"
            b"    public static class Inner {}\n"
            b"}\n"
        ),
        "cart.rb": b"class Cart\n  def add_item\n  end\nend\n",
        "README.md": (
            "# Shop\n\n"
            "Live: `Shop::restock_all`, `Shop#restock_all()`, `Cart#add_item`, `Cart::add_item()`, "
            "`Shop::Inner`, `std::vector`, `acme::Shop::restock_all`.\n"
            "Dead: `Shop::legacy_run()`, `Cart#remove_item`, `acme::Cart::gone_item`.\n"
        ).encode(),
    })
    assert cli.main(["map", "--repo", str(root), "--doc-sync", "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    dead = {(d["name"], d["owner"]) for d in data["docs_to_code"]["symbols"]}
    assert dead == {("Shop::legacy_run()", "Shop"), ("Cart#remove_item", "Cart"),
                    ("acme::Cart::gone_item", "Cart")}
