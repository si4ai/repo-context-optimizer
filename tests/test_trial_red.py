"""trial for card 1485, edge e: fails on the first attempt, passes on a re-run. reverted after."""
import os


def test_trial_fails_on_first_attempt_only():
    assert os.environ.get("GITHUB_RUN_ATTEMPT", "2") != "1", "first attempt fails on purpose"
