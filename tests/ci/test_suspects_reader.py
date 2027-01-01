"""Card 1594 step 5: suspects reads file content through SuspectReader and SuspectDiffReader.

A scan whose rows the facts store already holds reads no blob, and prints what a scan
with an empty store prints.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rco.ci import suspects  # noqa: E402
from rco.ci.suspects import SuspectDiffReader, SuspectReader  # noqa: E402
from rco.core import fixture, gitread  # noqa: E402
from rco.core.reader import BaseReader  # noqa: E402

FILES = {
    "app/p.py": "import os\n\n\ndef run(cmd):\n    os.system(cmd)\n",
    "app/v.py": "@login_required\ndef view(request):\n    return 1\n",
    "app/q.py": "x = 1\n",
}


def _findings(rep):
    return [(f.path, f.line, f.rule, f.confidence, f.text) for f in rep.findings]


def test_the_suspect_readers_are_views_of_the_reader(tmp_path):
    assert issubclass(SuspectReader, BaseReader) and issubclass(SuspectDiffReader, BaseReader)


def test_a_stored_tree_scan_reads_no_blob(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    monkeypatch.setenv("RCO_SUSPECTS_CLASSIFIER_MODE", "off")
    root, _ = fixture.make_repo(tmp_path / "r", FILES)
    first = suspects.suspects(root, [], False, None, [], [], "low", False)
    assert first.findings
    gitread.BLOB_READS.clear()
    again = suspects.suspects(root, [], False, None, [], [], "low", False)
    assert gitread.BLOB_READS == []
    assert _findings(again) == _findings(first)


def test_a_stored_diff_scan_reads_no_blob(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    monkeypatch.setenv("RCO_SUSPECTS_CLASSIFIER_MODE", "off")
    root, base = fixture.make_repo(tmp_path / "r", FILES)
    head = fixture.commit(root, {"app/v.py": "def view(request):\n    return 1\n",
                                 "app/q.py": "import os\nos.system('x')\n"})
    first = suspects.suspects(root, [base, head], True, None, [], [], "low", False)
    assert "auth-removed" in {f.rule for f in first.findings}
    gitread.BLOB_READS.clear()
    again = suspects.suspects(root, [base, head], True, None, [], [], "low", False)
    assert gitread.BLOB_READS == []
    assert _findings(again) == _findings(first)


def test_one_file_edit_in_rust_repo_reads_only_changed_blob(tmp_path, monkeypatch):
    """Card 1603 (W2): editing one file in a Rust+Ruby repo reads only that 1 blob, not every .rs/.rb file."""
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    monkeypatch.setenv("RCO_SUSPECTS_CLASSIFIER_MODE", "off")
    rust_files = {
        "Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n',
        "build.rs": "fn main() {}\n",
        "src/lib.rs": "pub mod a;\npub mod b;\npub mod c;\n",
        "src/a.rs": 'pub fn secret() { let _ = std::env::var("API_KEY"); }\n',
        "src/b.rs": 'pub fn send() { let _ = "https://example.invalid"; }\n',
        "src/c.rs": "pub fn other() -> i32 { 1 }\n",
        "pkg/tool.rb": "class Tool\n  def run; end\nend\n",
    }
    root, _ = fixture.make_repo(tmp_path / "rs", rust_files)
    first = suspects.suspects(root, [], False, None, [], [], "low", False)
    assert first.scanned == len(rust_files)

    # Edit build.rs: only 1 blob should be read
    fixture.commit(root, {"build.rs": "fn main() { /* edited */ }\n"})
    gitread.BLOB_READS.clear()
    suspects.suspects(root, [], False, None, [], [], "low", False)
    assert len(gitread.BLOB_READS) == 1

    # Edit src/c.rs: only 1 blob should be read
    fixture.commit(root, {"src/c.rs": "pub fn other() -> i32 { 2 }\n"})
    gitread.BLOB_READS.clear()
    suspects.suspects(root, [], False, None, [], [], "low", False)
    assert len(gitread.BLOB_READS) == 1
