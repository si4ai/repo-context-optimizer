"""rco metrics check routes to measure.metrics.check_file."""
from rco import cli
from rco.measure import metrics


def test_metrics_check_is_check_file(tmp_path):
    missing = tmp_path / "rco-metrics.json"
    assert cli.main(["metrics", "check", str(missing)]) == int(metrics.check_file(missing))
