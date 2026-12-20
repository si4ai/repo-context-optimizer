"""Card 1314: one JSON line per rco run in .rco/events.jsonl, safe under concurrent runs."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from rco import cli
from rco.core import fixture
from rco.measure import events
from rco.core.output import Exit

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parents[1]
FIELDS = {"v": int, "run": str, "ts": str, "cmd": str, "exit": int, "ms": int}


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


def _repo(tmp_path, rco_dir=True):
    repo, sha = fixture.make_repo(tmp_path / "repo", _files(HERE / "fixtures" / "forest_basic"))
    if rco_dir:
        (repo / ".rco").mkdir()
    return repo, sha


def _lines(repo: Path) -> list[dict]:
    raw = (repo / events.EVENTS_RELPATH).read_bytes()
    assert raw.endswith(b"\n")
    return [json.loads(x) for x in raw.decode("utf-8").splitlines()]


def _check_fields(ev: dict) -> None:
    for k, t in FIELDS.items():
        if k == "cmd":
            assert ev[k] is None or isinstance(ev[k], str), (k, ev[k])
            continue
        assert isinstance(ev[k], t), (k, ev[k])
    assert ev["v"] == 1
    assert re.fullmatch(r"[0-9a-f]{32}", ev["run"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", ev["ts"])
    assert ev["store"] is None or isinstance(ev["store"], str)
    assert ev["head"] is None or re.fullmatch(r"[0-9a-f]{40}", ev["head"])
    assert ev["ms"] >= 0
    allowed = {*FIELDS, "store", "head", "for"}
    if "for_cut" in ev:
        assert isinstance(ev["for_cut"], int) and ev["for_cut"] > 0
        assert ev["for"] is not None
        allowed = {*allowed, "for_cut"}
    map_keys = {"map_tokens", "map_skipped"}
    if map_keys & set(ev):
        assert map_keys <= set(ev)
        assert isinstance(ev["map_tokens"], int) and ev["map_tokens"] >= 0
        assert isinstance(ev["map_skipped"], bool)
        allowed = {*allowed, *map_keys}
    assert set(ev) == allowed


def test_one_line_per_run(tmp_path):
    repo, sha = _repo(tmp_path)
    r = str(repo)
    codes = [cli.main(["map", "--repo", r, "--format", "json", "--for", "src/app/cli.py"]),
             cli.main(["map", "--preload", "--repo", r]),
             cli.main(["tree", "--repo", r])]
    got = _lines(repo)
    assert [e["cmd"] for e in got] == ["map", "map", "tree"]
    assert [e["exit"] for e in got] == codes
    for e in got:
        _check_fields(e)
        assert e["head"] == sha
    assert got[0]["store"] is None and got[0]["for"] == ["src/app/cli.py"]
    assert got[1]["store"] == sha and got[1]["for"] is None  # pointer at exit
    assert got[2]["store"] == sha
    assert len({e["run"] for e in got}) == 3


def test_metrics_is_a_usage_error(tmp_path, capsys):
    repo, _ = _repo(tmp_path)
    cwd = os.getcwd()
    os.chdir(repo)
    try:
        code = cli.main(["metrics", "check", str(tmp_path / "nope.json")])
    finally:
        os.chdir(cwd)
    assert code == Exit.USAGE
    assert "invalid choice" in capsys.readouterr().err
    (ev,) = _lines(repo)
    assert ev["cmd"] is None and ev["exit"] == 2


def test_failed_run_still_logged(tmp_path):
    repo, _ = _repo(tmp_path)
    assert cli.main(["map", "no-such-sha", "--repo", str(repo)]) == Exit.USAGE
    (ev,) = _lines(repo)
    assert ev["cmd"] == "map" and ev["exit"] == 2


def test_help_and_version_are_not_runs(tmp_path, capsys):
    repo, _ = _repo(tmp_path)
    cwd = os.getcwd()
    os.chdir(repo)
    try:
        assert cli.main(["--version"]) == 0
        assert cli.main(["map", "--help"]) == 0
    finally:
        os.chdir(cwd)
    assert not (repo / events.EVENTS_RELPATH).exists()


def test_parallel_runs_no_torn_lines(tmp_path):
    """The done-when: N concurrent commands leave exactly N whole lines with distinct run ids."""
    repo, _ = _repo(tmp_path)
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    n = 12
    pack = [sys.executable, "-m", "rco", "map", "--repo", str(repo), "--for", "src/app/cli.py"]
    update = [sys.executable, "-m", "rco", "map", "--preload", "--repo", str(repo)]
    errs = [tmp_path / f"stderr{i}.txt" for i in range(n)]
    sinks = [e.open("wb") for e in errs]
    procs = [subprocess.Popen(update if i % 2 else pack, env=env, stdout=subprocess.DEVNULL,
                              stderr=sinks[i])
             for i in range(n)]
    for p in procs:
        p.wait(timeout=120)
    for f in sinks:
        f.close()
    got = _lines(repo)
    assert len(got) == n, [e.read_text(errors="replace") for e in errs if e.stat().st_size]
    assert len({e["run"] for e in got}) == n
    assert sorted(e["cmd"] for e in got) == ["map"] * n
    for e in got:
        _check_fields(e)


def test_log_failure_never_breaks_command(tmp_path, capsys):
    repo, _ = _repo(tmp_path)
    (repo / events.EVENTS_RELPATH).mkdir()
    assert cli.main(["map", "--repo", str(repo)]) == Exit.OK
    assert "events log not written" in capsys.readouterr().err


def test_no_rco_dir_no_write(tmp_path):
    repo, _ = _repo(tmp_path, rco_dir=False)
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "src/app/cli.py"]) == Exit.OK
    assert not (repo / ".rco").exists()
    assert fixture.git(repo, "status", "--porcelain", "--untracked-files=all") == ""


def test_not_a_git_repo_is_skipped(tmp_path):
    plain = tmp_path / "plain"
    (plain / ".rco").mkdir(parents=True)
    cli.main(["map", "--repo", str(plain)])
    assert not (plain / events.EVENTS_RELPATH).exists()


def test_pack_for_field(tmp_path):
    repo, _ = _repo(tmp_path)
    cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "src/app/cli.py", "src/app/core/engine.py"])
    (ev,) = _lines(repo)
    assert ev["for"] == ["src/app/cli.py", "src/app/core/engine.py"]
    assert "for_cut" not in ev


def test_line_cap(tmp_path):
    repo, _ = _repo(tmp_path)
    paths = [f"src/app/f{i:05d}.py" for i in range(700)]  # about 14 KB of paths
    assert len(json.dumps(paths)) > 10_000
    cli.main(["map", "--repo", str(repo), "--format", "json", "--for", *paths])
    raw = (repo / events.EVENTS_RELPATH).read_bytes()
    assert raw.count(b"\n") == 1 and len(raw) <= events.MAX_LINE
    (ev,) = _lines(repo)
    assert ev["cmd"] == "map" and 0 < len(ev["for"]) < len(paths)
    assert ev["for"] == paths[:len(ev["for"])]  # a prefix, in order
    assert ev["for_cut"] == len(paths) - len(ev["for"])
    _check_fields(ev)


def test_store_pointer_read_does_not_lock(tmp_path):
    """read_pointer works while another connection holds the write lock."""
    import sqlite3
    from rco.store.sqlite import SqliteStore, read_pointer
    db = tmp_path / "s" / "rco.db"
    s = SqliteStore(db)
    s.set_pointer("main", None, "a" * 40)
    con = sqlite3.connect(str(db), isolation_level=None)
    con.execute("BEGIN IMMEDIATE")
    try:
        assert read_pointer(db, "main") == "a" * 40
    finally:
        con.execute("ROLLBACK")
        con.close()
    assert read_pointer(tmp_path / "missing.db", "main") is None
    assert read_pointer(db, "other") is None


def test_for_paths_logged_as_repo_paths(tmp_path):
    repo, _ = _repo(tmp_path)
    abs_p = repo / "src/app/cli.py"
    cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "./src/app/cli.py", str(abs_p)])
    (ev,) = _lines(repo)
    assert ev["for"] == ["src/app/cli.py", "src/app/cli.py"]


def test_short_write_notes_and_keeps_exit(tmp_path, capsys, monkeypatch):
    repo, _ = _repo(tmp_path)
    real = os.write

    def short(fd, data):
        # Only the events line: other writes (git cat-file stdin) must be real.
        if (isinstance(data, (bytes, bytearray)) and data.startswith(b"{")
                and data.endswith(b"\n") and b'"run":' in data):
            return max(0, len(data) - 1)
        return real(fd, data)

    monkeypatch.setattr(os, "write", short)
    code = cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "src/app/cli.py"])
    assert code == Exit.OK
    assert "events log short write" in capsys.readouterr().err


def test_usage_error_logs_null_cmd(tmp_path):
    repo, _ = _repo(tmp_path)
    code = cli.main(["map", "--repo", str(repo), "--bogus"])
    assert code == 2
    (ev,) = _lines(repo)
    assert ev["cmd"] is None and ev["exit"] == 2
    _check_fields(ev)


def test_pack_fields_on_events_line(tmp_path):
    """Card 1351: a map run records map_tokens and map_skipped (no budget, card 1388)."""
    from rco.measure import events
    repo, _ = fixture.make_repo(tmp_path / "r", {"a.py": "print(1)\n"})
    (repo / ".rco").mkdir()
    t0 = __import__("time").monotonic()
    events.record(repo, "map", 0, t0, fields={
        "map_tokens": 80, "map_skipped": False,
    })
    rec = json.loads((repo / ".rco" / "events.jsonl").read_text().splitlines()[-1])
    assert rec["map_tokens"] == 80
    assert rec["map_skipped"] is False
    assert rec["cmd"] == "map"


def test_pack_without_rco_dir_notes_on_stderr(tmp_path, capsys):
    """No .rco/: events.record writes nothing in the tree (the command prints the record line)."""
    from rco.measure import events
    repo, _ = fixture.make_repo(tmp_path / "r", {"a.py": "print(1)\n"})
    assert not (repo / ".rco").exists()
    t0 = __import__("time").monotonic()
    events.record(repo, "map", 0, t0, fields={
        "map_tokens": 12, "map_skipped": True,
    })
    err = capsys.readouterr().err
    assert "map tokens=" not in err
    assert "budget" not in err
    assert "overrun" not in err
    assert not (repo / ".rco").exists()
    # no events file under the repo
    assert not list(repo.rglob("events.jsonl"))


def test_cli_pack_writes_pack_fields(tmp_path):
    repo, _ = fixture.make_repo(tmp_path / "r", {
        "pkg/__init__.py": "",
        "pkg/a.py": "X = 1\n",
        "pkg/b.py": "from pkg.a import X\n",
    })
    (repo / ".rco").mkdir()
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "pkg/b.py"]) == Exit.OK
    rec = json.loads((repo / ".rco" / "events.jsonl").read_text().splitlines()[-1])
    assert rec["cmd"] == "map"
    assert "map_tokens" in rec and rec["map_tokens"] >= 0
    assert "map_skipped" in rec
    assert not {"pack_budget", "pack_overrun"} & set(rec)


def test_cli_map_pins_skipped(tmp_path):
    """Card 1351 W1: map_skipped and map_tokens come from the map, not defaults."""
    # skip: --for a file that imports nothing in the repo
    skip_repo, _ = fixture.make_repo(tmp_path / "skip", {"a.py": "print(1)\n"})
    (skip_repo / ".rco").mkdir()
    assert cli.main(["map", "--repo", str(skip_repo), "--format", "json", "--for", "a.py"]) == Exit.OK
    rec = json.loads((skip_repo / ".rco" / "events.jsonl").read_text().splitlines()[-1])
    assert rec["cmd"] == "map"
    assert rec["map_skipped"] is True

    repo, sha = fixture.make_repo(tmp_path / "real", {
        "pkg/__init__.py": "",
        "pkg/a.py": "X = 1\n",
        "pkg/b.py": "from pkg.a import X\n",
    })
    (repo / ".rco").mkdir()
    out = tmp_path / "map.json"
    assert cli.main(["map", "--repo", str(repo), "--format", "json", "--for", "pkg/b.py", "--out", str(out)]) == Exit.OK
    rec = json.loads((repo / ".rco" / "events.jsonl").read_text().splitlines()[-1])
    assert rec["map_skipped"] is False
    assert rec["map_tokens"] == json.loads(out.read_text())["used"] > 0
