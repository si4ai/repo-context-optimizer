"""Card 1594 step 5: prose reads file content through ProseReader, and mine gives the same
prose from the reader's rows as from the file bytes."""
from __future__ import annotations

from rco.core import fixture, gitread
from rco.core.reader import BaseReader
from rco.core.sources import Sources
from rco.core.model import Module
from rco.prose import ProseReader
from rco.prose.mine import mine

FILES = {
    "pkg/__init__.py": "",
    "pkg/a.py": '"""A module."""\nx = 1\n',
    "pkg/b.py": "y = 2\n",
    "pkg/README.md": "# Title\n\nReadme says hello.\nMore.\n\nSecond para.\n",
    "lib/__init__.py": '"""Lib package."""\n',
    "lib/c.py": "z = 3\n",
    "lib/d.py": '"""D."""\n',
}


def test_prose_reader_is_a_view_of_the_reader():
    assert issubclass(ProseReader, BaseReader)


def test_mine_from_reader_rows_equals_mine_from_bytes(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    root, sha = fixture.make_repo(tmp_path / "r", FILES)
    ents = gitread.ls_tree(root, sha)
    raw = gitread.read_blobs(root, [e.blob for e in ents])
    by_bytes = {e.path: raw[e.blob] for e in ents}
    sources = Sources(root, ents)
    rows = sources.reader.like(ProseReader).get(sources, [e.path for e in ents])
    for files in (("pkg/__init__.py", "pkg/a.py", "pkg/b.py", "pkg/README.md"),
                  ("lib/__init__.py", "lib/c.py", "lib/d.py")):
        m = Module(files[0].split("/")[0], files)
        assert mine(m, rows) == mine(m, by_bytes)
    assert mine(Module("pkg", ("pkg/__init__.py", "pkg/a.py", "pkg/b.py", "pkg/README.md")), rows) == "Readme says hello. More."
    gitread.BLOB_READS.clear()
    again = Sources(root, ents)
    again.reader.like(ProseReader).get(again, [e.path for e in ents])
    assert gitread.BLOB_READS == []  # stored rows read no blob
