"""rco replay routes to measure.replay with the token counter."""
from rco.core.forest_model import DEFAULT_BUDGET
from rco.measure import metrics, replay


def test_replay_is_measure_replay(repo, via_cli, direct):
    root, _, _ = repo
    name, count = metrics.counter()
    want = replay.replay(root, 10, DEFAULT_BUDGET, 50, count, name, since=None)
    assert via_cli("replay", "--repo", str(root)) == direct(want)
