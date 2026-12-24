"""Doc-sync --diff [BASE] scoping and the --strict PR gate (card 1611)."""
from __future__ import annotations

import json

from rco import cli
from rco.core import docsync, fixture, gitread
from rco.store import facts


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
