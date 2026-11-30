"""rco metrics measure refuses an unreadable --map and writes rco-metrics.json."""
import pytest

from rco import cli
from rco.core.output import Exit, UsageError
from rco.measure import metrics


def test_read_map(tmp_path):
    assert metrics.read_map(None) == ""
    (tmp_path / "m.json").write_text('{"notes": []}', encoding="utf-8")
    assert metrics.read_map(str(tmp_path / "m.json")) == '{"notes": []}'
    (tmp_path / "empty.json").write_text("", encoding="utf-8")
    assert metrics.read_map(str(tmp_path / "empty.json")) == ""
    with pytest.raises(UsageError):
        metrics.read_map(str(tmp_path / "missing.json"))
    (tmp_path / "p.md").write_text("# rco pack\n", encoding="utf-8")
    with pytest.raises(UsageError):  # card 1388: markdown is not read back
        metrics.read_map(str(tmp_path / "p.md"))


def test_measure_writes_the_metrics_file(repo, tmp_path):
    root, base, head = repo
    out = tmp_path / "m.json"
    code = cli.main(["metrics", "measure", "--repo", str(root), "--base", base, "--head", head,
                     "--pr", "1", "--format", "json", "--out", str(out)])
    assert code == Exit.OK and b'"pr"' in out.read_bytes()
    assert b"pack_budget" not in out.read_bytes()
