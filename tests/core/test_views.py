"""Card 1594 step 3: the #356 indexes and docs views come from named readers.

LangReader (repo_facts, file edges, entry points), LayoutReader, TokenReader, DocReader and
ContractReader (call sites). Each view keeps the cache row it had, so a store filled before
the change is read back without reading a blob again. After a one-file change, map,
map --for, forest, map --doc-refs and merge-check read at most the changed file's two blobs."""
from __future__ import annotations

import pytest

from rco import cli
from rco.core import fixture, gitread
from rco.core.reader import BaseReader
from rco.core.views import ContractReader, DocReader, LangReader, LayoutReader, TokenReader

from tests.test_reread_per_file import CHANGE, FILES, repo  # noqa: F401  (the repo fixture)


def test_every_step3_view_is_a_reader():
    for cls in (LangReader, LayoutReader, TokenReader, DocReader, ContractReader):
        assert issubclass(cls, BaseReader)


def _run(root, argv, capsys):
    code = cli.main([*argv, "--repo", str(root)])
    assert code in (0, 1)
    return capsys.readouterr().out


# (argv before the change, argv after it); B base, X main before, C the one-file change
RUNS = {
    "map": (["map"], ["map"]),
    "map --for": (["map", "--for", "pkg/core.py"], ["map", "--for", "pkg/core.py"]),
    "map --for changed": (["map", "--for", CHANGE], ["map", "--for", CHANGE]),
    "forest": (["forest"], ["forest"]),
    "map --doc-refs": (["map", "--doc-refs"], ["map", "--doc-refs"]),
    "merge-check": (["merge-check", "--order", "other", "main", "--onto", "B"],
                    ["merge-check", "--order", "other", "chg", "--onto", "X"]),
}


@pytest.mark.parametrize("case", list(RUNS))
def test_a_warm_store_reads_no_blob(repo, case, capsys, monkeypatch):  # noqa: F811
    root, base, x = repo
    before, _ = RUNS[case]
    sub = {"B": base, "X": x}
    before = [sub.get(a, a) for a in before]
    _run(root, before, capsys)
    got: list[str] = []
    real = gitread._read_blobs
    monkeypatch.setattr(gitread, "_read_blobs", lambda r, want: got.extend(want) or real(r, want))
    _run(root, before, capsys)
    assert got == [], f"warm rco {case} read {len(got)} blob(s)"


@pytest.mark.parametrize("case", list(RUNS))
def test_a_one_file_change_reads_at_most_two_blobs(repo, case, capsys, monkeypatch):  # noqa: F811
    root, base, x = repo
    before, after = RUNS[case]
    sub = {"B": base, "X": x}
    _run(root, [sub.get(a, a) for a in before], capsys)
    c = fixture.commit(root, {CHANGE: FILES[CHANGE] + "\n# one more line\n"})
    fixture.git(root, "branch", "-f", "chg", c)
    sub["chg"] = "chg"
    changed = {fixture.git(root, "rev-parse", f"{r}:{CHANGE}").strip() for r in (c, x)}
    got: list[str] = []
    real = gitread._read_blobs
    monkeypatch.setattr(gitread, "_read_blobs", lambda r, want: got.extend(want) or real(r, want))
    _run(root, [sub.get(a, a) for a in after], capsys)
    assert len(got) <= 2, f"rco {case} read {len(got)} blob(s) after a one-file change"
    assert set(got) <= changed, f"rco {case} read {len(set(got) - changed)} unchanged blob(s)"
