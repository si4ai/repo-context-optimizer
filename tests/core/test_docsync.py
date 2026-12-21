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
