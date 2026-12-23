"""rco.toml settings: the store backend, its path, adapters, and affected ignores."""
import sys

import pytest

from rco import cli
from rco.core import config, fixture
from rco.core.output import Exit, UsageError
from rco.store import MemoryStore
from rco.store.sqlite import DB_RELPATH


def test_parse_defaults_and_errors(capsys):
    assert config.parse("") == config.Config()
    c = config.parse('backend = "sqlite"\n[store]\npath = "x/r.db"\n[tests]\nignore = ["*.md"]\n')
    assert c.store == {"path": "x/r.db"} and c.tests_ignore == ("*.md",)
    assert config.parse("[[module]\n") == config.Config()
    assert "not valid TOML" in capsys.readouterr().err
    for bad in ("backend = 3\n", "store = 1\n", '[store]\npath = ""\n', "[tests]\nignore = [1]\n",
                "[affected]\nignore = [1]\n", '[affected]\nignore = []\n[tests]\nignore = []\n'):
        with pytest.raises(UsageError):
            config.parse(bad)


def _repo(tmp_path):
    return fixture.make_repo(tmp_path / "r", {"pkg/a.py": '"""A."""\ndef f():\n    pass\n'})


def test_default_store_and_read_only_commands(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    assert config.open_store(repo, create=False) is None
    assert not (repo / ".rco").exists()  # read-only commands never create a store
    assert cli.main(["map", "--preload", "--repo", str(repo)]) == Exit.OK
    assert (repo / DB_RELPATH).exists()
    assert config.open_store(repo / "pkg", create=False) is not None  # from a subdirectory too
    assert fixture.git(repo, "status", "--porcelain", "--untracked-files=all") == ""


def test_store_path_from_rco_toml(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    (repo / "rco.toml").write_text('[store]\npath = "cache/rco/rco.db"\n')
    assert cli.main(["map", "--preload", "--repo", str(repo)]) == Exit.OK
    assert (repo / "cache/rco/rco.db").exists() and not (repo / ".rco").exists()
    assert cli.main(["map", "--repo", str(repo)]) == Exit.OK  # prose read from that store
    assert "A." in capsys.readouterr().out


def test_unshipped_and_unknown_backends_are_usage_errors(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    for name, msg in (("mill", "not shipped"), ("nope", "no backend 'nope'")):
        (repo / "rco.toml").write_text(f'backend = "{name}"\n')
        assert cli.main(["map", "--preload", "--repo", str(repo)]) == Exit.USAGE
        assert msg in capsys.readouterr().err


def test_rco_toml_usage_error_keeps_the_rco_prefix(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    (repo / "rco.toml").write_text('backend = "mill"\n')
    assert cli.main(["map", "--preload", "--repo", str(repo)]) == Exit.USAGE
    assert capsys.readouterr().err.startswith("rco: rco.toml: backend 'mill' needs ")


ADAPTER = '''
from rco.store import MemoryStore
CALLS = []
def make(repo, options):
    CALLS.append((repo.name, dict(options)))
    return STORE
STORE = MemoryStore()
'''


def test_entry_point_adapter(tmp_path, monkeypatch, capsys):
    site = tmp_path / "site"
    (site / "rco_fake_backend-1.0.dist-info").mkdir(parents=True)
    (site / "rco_fake_backend-1.0.dist-info" / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: rco-fake-backend\nVersion: 1.0\n")
    (site / "rco_fake_backend-1.0.dist-info" / "entry_points.txt").write_text(
        "[rco.backends]\nfake = rco_fake_backend:make\n")
    (site / "rco_fake_backend.py").write_text(ADAPTER)
    monkeypatch.syspath_prepend(str(site))
    repo, sha = _repo(tmp_path)
    (repo / "rco.toml").write_text('backend = "fake"\n[store]\nurl = "memory://"\n')
    assert cli.main(["map", "--preload", "--repo", str(repo)]) == Exit.OK
    mod = sys.modules["rco_fake_backend"]
    assert mod.CALLS == [("r", {"url": "memory://"})]
    assert isinstance(mod.STORE, MemoryStore) and mod.STORE.get_pointer("main") == sha
    assert not (repo / ".rco").exists()



def test_reserved_backend_name_blocks_until_unreserved(tmp_path, monkeypatch, capsys):
    site = tmp_path / "site"
    (site / "rco_fake_mill-1.0.dist-info").mkdir(parents=True)
    (site / "rco_fake_mill-1.0.dist-info" / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: rco-fake-mill\nVersion: 1.0\n")
    (site / "rco_fake_mill-1.0.dist-info" / "entry_points.txt").write_text(
        "[rco.backends]\nmill = rco_fake_mill:make\n")
    (site / "rco_fake_mill.py").write_text(ADAPTER)
    monkeypatch.syspath_prepend(str(site))
    repo, sha = _repo(tmp_path)
    (repo / "rco.toml").write_text('backend = "mill"\n')
    assert "mill" in config.NOT_SHIPPED
    assert cli.main(["map", "--preload", "--repo", str(repo)]) == Exit.USAGE  # still reserved
    assert "not shipped" in capsys.readouterr().err
    assert "rco_fake_mill" not in sys.modules
    monkeypatch.delitem(config.NOT_SHIPPED, "mill")  # the shipping change drops the name
    assert cli.main(["map", "--preload", "--repo", str(repo)]) == Exit.OK
    assert sys.modules["rco_fake_mill"].STORE.get_pointer("main") == sha


def test_no_shipped_backend_keeps_a_reserved_name():
    import tomllib
    from pathlib import Path

    py = tomllib.loads((Path(__file__).resolve().parents[2] / "pyproject.toml").read_text())
    shipped = py["project"].get("entry-points", {}).get(config.ENTRY_POINT_GROUP, {})
    assert not set(shipped) & set(config.NOT_SHIPPED), "remove shipped names from NOT_SHIPPED"

def test_tests_ignore_from_rco_toml(tmp_path, capsys):
    repo, s1 = _repo(tmp_path)
    s2 = fixture.commit(repo, {"data.csv": "x\n"})
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    assert '"run_all":true' in capsys.readouterr().out
    (repo / "rco.toml").write_text('[tests]\nignore = ["*.csv"]\n')
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    assert '"run_all":false' in capsys.readouterr().out


def test_old_affected_section_still_reads_with_a_warning(tmp_path, capsys):
    # card 1400: [affected] is now [tests]; the old section keeps working and says so.
    c = config.parse('[affected]\nignore = ["*.csv"]\n')
    assert c.tests_ignore == ("*.csv",)
    assert "[affected] is now [tests]" in capsys.readouterr().err


def test_a_store_restored_from_a_ci_cache_is_reused(tmp_path, capsys):
    """The CI cache recipe: save .rco/ after a run, restore it into a fresh clone."""
    import json
    import shutil
    import subprocess

    repo, s1 = fixture.make_repo(tmp_path / "r", {"a/x.py": "def f():\n    pass\n",
                                                   "b/y.py": "def g():\n    pass\n"})
    assert cli.main(["map", "--preload", "--repo", str(repo), "--name", "main"]) == Exit.OK
    s2 = fixture.commit(repo, {"b/y.py": "def g(x):\n    pass\n"})
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True)
    shutil.copytree(repo / ".rco", clone / ".rco")  # actions/cache restore
    capsys.readouterr()
    assert cli.main(["map", "--preload", "--repo", str(clone), "--name", "main", "--format", "json"]) == Exit.OK
    res = json.loads(capsys.readouterr().out)
    assert res["swapped"] and res["old"] == s1 and res["new"] == s2
    assert res["extracted"] == ["b"]  # module a came from the cache


def test_tests_os_smoke_from_rco_toml():
    assert config.parse("").tests_os_smoke == ()
    assert config.parse('[tests]\nos_smoke = ["tests/test_cli.py", "e2e/*"]\n').tests_os_smoke == (
        "tests/test_cli.py", "e2e/*")
    for bad in ('[tests]\nos_smoke = "tests/a.py"\n', "[tests]\nos_smoke = [1]\n"):
        with pytest.raises(UsageError):
            config.parse(bad)


def test_tests_cautious_from_rco_toml(tmp_path, capsys):
    # the direct set by default; [tests] cautious = true widens every rco tests run
    assert config.parse("").tests_cautious is False
    assert config.parse("[tests]\ncautious = true\n").tests_cautious is True
    repo, s1 = _repo(tmp_path)
    s2 = fixture.commit(repo, {"README.md": "y\n"})
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    assert '"cautious":false' in capsys.readouterr().out
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json", "--cautious"]) == Exit.OK
    assert '"cautious":true' in capsys.readouterr().out
    (repo / "rco.toml").write_text("[tests]\ncautious = true\n")
    assert cli.main(["tests", "--repo", str(repo), s1, s2, "--format", "json"]) == Exit.OK
    assert '"cautious":true' in capsys.readouterr().out
