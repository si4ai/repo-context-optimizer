"""The parse coordinator (card 1373): worker count and byte-identical maps."""
from rco.core import build, coord, fixture, pack


def test_worker_count_is_zero_when_nothing_is_uncached(monkeypatch):
    monkeypatch.delenv("RCO_WORKERS", raising=False)
    assert coord.worker_count(0) == 0
    monkeypatch.setenv("RCO_WORKERS", "8")
    assert coord.worker_count(0) == 0
    monkeypatch.setenv("RCO_WORKERS", "1")
    assert coord.worker_count(50) == 0
    monkeypatch.setenv("RCO_WORKERS", "4")
    assert coord.worker_count(50) == 4


def test_build_map_is_byte_identical_at_1_and_4_workers(tmp_path, monkeypatch):
    files = {f"m{i:02d}/a.py": f"def f{i}():\n    return {i}\n" for i in range(16)}
    repo, sha = fixture.make_repo(tmp_path / "r", files)
    monkeypatch.setenv("RCO_WORKERS", "1")
    one = build.build_map(repo, sha)
    # a fresh facts file, 4 workers, same sha
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "facts4.db"))
    monkeypatch.setenv("RCO_WORKERS", "4")
    four = build.build_map(repo, sha)
    assert one == four


def test_pack_is_byte_identical_at_1_and_4_workers(tmp_path, monkeypatch):
    files = {f"m{i:02d}/a.py": f"import m00.a\n\ndef f{i}():\n    return m00.a.f0()\n"
             if i else "def f0():\n    return 0\n" for i in range(16)}
    repo, sha = fixture.make_repo(tmp_path / "r", files)
    monkeypatch.setenv("RCO_WORKERS", "1")
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "p1.db"))
    a = pack.pack_markdown(pack.pack(repo, sha, for_paths=["m00/a.py"], budget=4000,
                                    fit_to_imports=False))
    monkeypatch.setenv("RCO_WORKERS", "4")
    monkeypatch.setenv("RCO_FACTS_DB", str(tmp_path / "p4.db"))
    b = pack.pack_markdown(pack.pack(repo, sha, for_paths=["m00/a.py"], budget=4000,
                                    fit_to_imports=False))
    assert a == b
    # warm, same store, still identical
    c = pack.pack_markdown(pack.pack(repo, sha, for_paths=["m00/a.py"], budget=4000,
                                    fit_to_imports=False))
    assert a == c


def test_a_bad_rco_workers_is_a_usage_error(tmp_path, monkeypatch, capsys):
    import pytest
    from rco import cli
    from rco.core.output import Exit, UsageError
    for raw in ("abc", "2.5"):
        monkeypatch.setenv("RCO_WORKERS", raw)
        with pytest.raises(UsageError):
            coord.worker_count(50)
    repo, sha = fixture.make_repo(tmp_path / "r", {"a.py": "def f():\n    return 1\n"})
    monkeypatch.setenv("RCO_WORKERS", "abc")
    assert cli.main(["pack", sha, "--repo", str(repo)]) == int(Exit.USAGE)
    err = capsys.readouterr().err
    assert "RCO_WORKERS" in err and "internal error" not in err
