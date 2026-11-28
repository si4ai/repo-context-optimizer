"""rco metrics measure refuses an unreadable --pack and writes rco-metrics.json."""
import pytest

from rco import cli
from rco.core.output import Exit, UsageError
from rco.measure import metrics


def test_read_pack(tmp_path):
    assert metrics.read_pack(None) == ""
    (tmp_path / "p.md").write_text("x", encoding="utf-8")
    assert metrics.read_pack(str(tmp_path / "p.md")) == "x"
    with pytest.raises(UsageError):
        metrics.read_pack(str(tmp_path / "missing.md"))


def test_measure_writes_the_metrics_file(repo, tmp_path):
    root, base, head = repo
    out = tmp_path / "m.json"
    code = cli.main(["metrics", "measure", "--repo", str(root), "--base", base, "--head", head,
                     "--pr", "1", "--format", "json", "--out", str(out)])
    assert code == Exit.OK and b'"pr"' in out.read_bytes()
