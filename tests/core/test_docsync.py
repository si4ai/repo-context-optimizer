"""Tests for bidirectional docs <-> code consistency (`rco map --doc-sync`, card 1611)."""
from __future__ import annotations

import json

import pytest

from rco import cli
from rco.core import config, docsync, fixture, gitread
from rco.core.output import UsageError
from rco.store import facts


SYNTH_FILES = {
    "README.md": (
        b"# tool\n\n"
        b"Run `tool run --dry-run` using `pkg/core/api.py` (`pkg.core.api`).\n\n"
        b"Stale CLI: `tool purge` and `tool run --bogus`.\n"
        b"Stale paths: `pkg/gone.py` and `pkg.missing`.\n\n"
        b"```sh\n"
        b"# example output from another repo should not flag dead paths\n"
        b"pkg/example_only/fake.py\n"
        b"```\n"
    ),
    "docs/guide.md": (
        b"# Guide\n\n"
        b"The `pkg/core` module exposes `fetch_item`.\n"
        b"Old doc ref: `docs/deleted.md`.\n"
    ),
    "pkg/__init__.py": b"",
    "pkg/core/__init__.py": b"",
    "pkg/core/api.py": (
        b"\"\"\"Core API.\"\"\"\n"
        b"import argparse\n\n"
        b"def fetch_item(item_id: int) -> str:\n"
        b"    return str(item_id)\n\n"
        b"def _helper() -> None:\n"
        b"    pass\n\n"
        b"def make_parser():\n"
        b"    p = argparse.ArgumentParser(prog='tool')\n"
        b"    sub = p.add_subparsers(dest='cmd')\n"
        b"    run = sub.add_parser('run', help='run it')\n"
        b"    run.add_argument('--dry-run', action='store_true', help='preview')\n"
        b"    run.add_argument('--hidden', action='store_true', help='undocumented flag')\n"
        b"    sub.add_parser('secret', help='undocumented subcommand')\n"
        b"    return p\n"
    ),
    "pkg/internal/__init__.py": b"",
    "pkg/internal/worker.py": (
        b"\"\"\"Undocumented subsystem.\"\"\"\n"
        b"import argparse\n\n"
        b"def run_worker() -> int:\n"
        b"    return 0\n\n"
        b"def main():\n"
        b"    p = argparse.ArgumentParser(prog='worker.py')\n"
        b"    p.add_argument('--once', action='store_true')\n"
        b"    return p\n"
    ),
    "tests/test_api.py": b"def test_ok():\n    assert True\n",
}


def _make_synth(tmp_path):
    root, sha = fixture.make_repo(tmp_path / "repo", SYNTH_FILES)
    return root, sha


def test_doc_sync_default_markdown_and_json_cover_both_directions(tmp_path, capsys):
    root, _sha = _make_synth(tmp_path)

    # Default output is compact Markdown
    rc = cli.main(["map", "--repo", str(root), "--doc-sync"])
    assert rc == 0
    md = capsys.readouterr().out
    assert "# rco doc sync" in md
    assert "## Docs -> Code" in md
    assert "## Code -> Docs" in md
    assert "### Trees" in md
    assert "### Forest" in md
    assert "`purge` under `tool`" in md
    assert "`--bogus` under `tool run`" in md
    assert "path `pkg/gone.py`" in md
    assert "module `pkg.missing`" in md
    assert "pkg/example_only/fake.py" not in md
    assert "pkg/internal" in md

    # Explicit --format json emits structured rco.docsync/1
    rc = cli.main(["map", "--repo", str(root), "--doc-sync", "--format", "json"])
    assert rc == 0
    raw1 = capsys.readouterr().out
    data = json.loads(raw1)
    assert data["schema"] == "rco.docsync/1"

    # Docs -> Code (trees)
    dead_trees = {(d["name"], d["command"]) for d in data["docs_to_code"]["trees"]}
    assert ("purge", "tool") in dead_trees
    assert ("--bogus", "tool run") in dead_trees

    # Docs -> Code (forest)
    dead_forest = {(d["kind"], d["name"]) for d in data["docs_to_code"]["forest"]}
    assert ("path", "pkg/gone.py") in dead_forest
    assert ("path", "docs/deleted.md") in dead_forest
    assert ("module", "pkg.missing") in dead_forest
    assert ("path", "pkg/core/api.py") not in dead_forest
    assert ("module", "pkg.core.api") not in dead_forest
    assert ("path", "pkg/example_only/fake.py") not in dead_forest

    # Code -> Docs (trees)
    undoc_cli = {(d["kind"], d["name"]) for d in data["code_to_docs"]["trees"]["cli"]}
    assert ("command", "tool secret") in undoc_cli
    assert ("flag", "tool run --hidden") in undoc_cli
    assert ("command", "tool run") not in undoc_cli
    assert ("flag", "tool run --dry-run") not in undoc_cli
    unlinked = {d["module"] for d in data["code_to_docs"]["trees"]["unlinked_modules"]}
    assert "pkg/internal" in unlinked
    assert "pkg/core" not in unlinked

    # Code -> Docs (forest)
    undoc_mods = {d["id"] for d in data["code_to_docs"]["forest"]["undocumented_modules"]}
    assert "pkg/internal" in undoc_mods
    assert "pkg/core" not in undoc_mods
    assert "tests" not in undoc_mods
    undoc_eps = {(d["module"], d["entry_point"])
                 for d in data["code_to_docs"]["forest"]["undocumented_entrypoints"]}
    assert ("pkg/internal", "worker.py") in undoc_eps
    assert ("pkg/core", "tool") not in undoc_eps

    # Deterministic across repeated runs
    rc = cli.main(["map", "--repo", str(root), "--doc-sync", "--format", "json"])
    assert rc == 0
    assert capsys.readouterr().out == raw1


def test_doc_sync_ignore_cli_and_config(tmp_path, capsys):
    root, _sha = _make_synth(tmp_path)

    # CLI --ignore skips doc paths and code subsystems
    rc = cli.main(["map", "--repo", str(root), "--doc-sync", "--format", "json",
                   "--ignore", "docs/**", "--ignore", "pkg/internal/**"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    dead_forest = {(d["kind"], d["name"]) for d in data["docs_to_code"]["forest"]}
    assert ("path", "docs/deleted.md") not in dead_forest
    undoc_mods = {d["id"] for d in data["code_to_docs"]["forest"]["undocumented_modules"]}
    assert "pkg/internal" not in undoc_mods

    # [docs] ignore in rco.toml is honored automatically
    (root / "rco.toml").write_text(
        '[docs]\nignore = ["docs/**", "pkg/internal/**"]\n', encoding="utf-8")
    rc = cli.main(["map", "--repo", str(root), "--doc-sync", "--format", "json"])
    assert rc == 0
    data2 = json.loads(capsys.readouterr().out)
    assert data2["ignore"] == ["docs/**", "pkg/internal/**"]
    assert all(d["id"] != "pkg/internal"
               for d in data2["code_to_docs"]["forest"]["undocumented_modules"])


def test_config_docs_ignore_validation():
    cfg = config.parse('[docs]\nignore = ["docs/baseline/**"]\n')
    assert cfg.docs_ignore == ("docs/baseline/**",)
    with pytest.raises(UsageError):
        config.parse('docs = "bad"\n')
    with pytest.raises(UsageError):
        config.parse('[docs]\nignore = "not-a-list"\n')


def test_doc_sync_zero_duplicate_blob_reads(tmp_path):
    from rco.core import pack
    root, sha = _make_synth(tmp_path)
    p = pack.live_pack(root, sha, None, None, lambda *_: None)
    report = pack.PackReport(p, "")

    with facts.scope():
        gitread.BLOB_READS.clear()
        r1 = docsync.run_doc_sync(report, root, sha)
        cold_reads = list(gitread.BLOB_READS)
        # No blob is read twice on a cold run
        assert len(cold_reads) == len(set(cold_reads))

        gitread.BLOB_READS.clear()
        r2 = docsync.run_doc_sync(report, root, sha)
        # Warm run hits the facts cache: zero blob reads
        assert gitread.BLOB_READS == []
        assert r1.to_obj() == r2.to_obj()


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


def test_doc_sync_diff_and_strict_pr_gate(tmp_path, capsys):
    root, base_sha = fixture.make_repo(tmp_path / "diffrepo", {
        "pkg/__init__.py": "",
        "pkg/cli.py": (
            "import argparse\n"
            "def main():\n"
            "    p = argparse.ArgumentParser(prog='tool')\n"
            "    sub = p.add_subparsers()\n"
            "    r = sub.add_parser('run')\n"
            "    r.add_argument('--keep', action='store_true')\n"
            "    r.add_argument('--old-flag', action='store_true')\n"
            "    return p.parse_args()\n"
        ),
        "pkg/stale.py": "def legacy():\n    return 1\n",
        "README.md": (
            "# Tool\n\n"
            "Pre-existing dead ref: `tool ghost` and `pkg/already_gone.py`.\n"
            "Current: `tool run --keep` and `tool run --old-flag` in `pkg/stale.py`.\n"
        ),
    })

    # Clean commit touching only a comment: --diff --strict exits 0 despite pre-existing drift!
    (root / "pkg" / "__init__.py").write_text("# clean touch\n", encoding="utf-8")
    fixture.git(root, "add", "-A")
    fixture.git(root, "commit", "-q", "-m", "clean")

    rc = cli.main(["map", "--repo", str(root), "--doc-sync", "--diff", base_sha, "--strict", "--format", "json"])
    assert rc == 0
    clean_data = json.loads(capsys.readouterr().out)
    assert clean_data["diff"]["base"] == base_sha
    assert clean_data["docs_to_code"]["trees"] == []
    assert clean_data["docs_to_code"]["forest"] == []

    # Now delete pkg/stale.py and remove --old-flag without updating README.md:
    (root / "pkg" / "stale.py").unlink()
    (root / "pkg" / "cli.py").write_text(
        "import argparse\n"
        "def main():\n"
        "    p = argparse.ArgumentParser(prog='tool')\n"
        "    sub = p.add_subparsers()\n"
        "    r = sub.add_parser('run')\n"
        "    r.add_argument('--keep', action='store_true')\n"
        "    r.add_argument('--undoc-new', action='store_true')\n"
        "    return p.parse_args()\n",
        encoding="utf-8",
    )
    fixture.git(root, "add", "-A")
    fixture.git(root, "commit", "-q", "-m", "break docs")

    rc = cli.main(["map", "--repo", str(root), "--doc-sync", "--diff", "--strict", "--format", "json"])
    assert rc == 1
    drift = json.loads(capsys.readouterr().out)
    dead_cli = {(d["name"], d["command"]) for d in drift["docs_to_code"]["trees"]}
    dead_forest = {d["name"] for d in drift["docs_to_code"]["forest"]}
    undoc_cli = {d["name"] for d in drift["code_to_docs"]["trees"]["cli"]}

    # Caught the newly broken docs AND newly undocumented flag, while ignoring pre-existing drift!
    assert ("--old-flag", "tool run") in dead_cli
    assert ("ghost", "tool") not in dead_cli
    assert "pkg/stale.py" in dead_forest
    assert "pkg/already_gone.py" not in dead_forest
    assert "tool run --undoc-new" in undoc_cli

    # --diff / --strict without --doc-sync is a UsageError (exit 2)
    rc_bad = cli.main(["map", "--repo", str(root), "--strict"])
    assert rc_bad == 2
    capsys.readouterr()

    # Zero duplicate blob reads in --diff mode too
    from rco.core import pack
    head_sha = gitread.resolve(root, "HEAD")
    p = pack.live_pack(root, head_sha, None, None, lambda *_: None)
    report = pack.PackReport(p, "")
    with facts.scope():
        gitread.BLOB_READS.clear()
        docsync.run_doc_sync(report, root, head_sha, diff_base=base_sha, strict=True)
        cold = list(gitread.BLOB_READS)
        assert len(cold) == len(set(cold))
        gitread.BLOB_READS.clear()
        docsync.run_doc_sync(report, root, head_sha, diff_base=base_sha, strict=True)
        assert gitread.BLOB_READS == []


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
