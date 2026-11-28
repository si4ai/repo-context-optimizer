"""rco metrics summary routes to measure.metrics.summarize; --json means --format json."""
from rco import cli
from rco.core.output import Exit
from rco.measure import metrics


def test_summary_is_summarize_and_json_flag_means_json(repo, tmp_path, capsys, direct, monkeypatch):
    monkeypatch.chdir(tmp_path)  # the events line goes to the cwd's repo: never this checkout's
    root, base, head = repo
    m = tmp_path / "m"
    m.mkdir()
    assert cli.main(["metrics", "measure", "--repo", str(root), "--base", base, "--head", head,
                     "--pr", "1", "--format", "json", "--out", str(m / "rco-metrics.json")]) == Exit.OK
    capsys.readouterr()
    code = cli.main(["metrics", "summary", str(m), "--json"])
    got = capsys.readouterr().out.encode()
    assert (code, got) == direct(metrics.summarize([m]))
