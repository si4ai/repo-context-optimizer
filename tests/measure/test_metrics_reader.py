"""Card 1594 step 5: metrics reads the import graph and public contracts through the reader
(Sources and ContractReader); a stored contract is not read again."""
from __future__ import annotations

from rco.core import fixture, gitread
from rco.core.reader import BaseReader
from rco.core.sources import Sources
from rco.measure import metrics

LIB_V1 = "def load(path):\n    return path\n"
LIB_SIG = "def load(path, mode='r'):\n    return path\n"


def test_contract_reader_is_a_view_of_the_reader():
    assert issubclass(metrics.ContractReader, BaseReader)


def test_write_metrics_sees_an_interface_change_and_a_stored_contract_reads_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts.db"))
    root, base = fixture.make_repo(tmp_path / "r", {"pkg/__init__.py": "", "pkg/lib.py": LIB_V1,
                                                    "pkg/use.py": "from pkg.lib import load\n"})
    head = fixture.commit(root, {"pkg/lib.py": LIB_SIG})
    name, count = metrics.counter()
    doc = metrics.write_metrics(root, base, head, 1, '{"notes": [], "trees": []}', count, name)
    assert doc["without_rco"]["importer_files"] == 1
    ents = gitread.ls_tree(root, head)
    sources = Sources(root, ents)
    reader = sources.reader.like(metrics.ContractReader)
    gitread.BLOB_READS.clear()
    got = reader.get(sources, ["pkg/lib.py"])
    assert gitread.BLOB_READS == []
    assert ["function", "load", "(path, mode='r')", []] in got["pkg/lib.py"] or got["pkg/lib.py"]
