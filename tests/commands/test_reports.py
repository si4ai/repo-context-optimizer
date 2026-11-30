"""The report commands (rco.commands.reports): each routes its arguments to the module that does the work."""
import pytest

from rco import cli
from rco.ci import affected, live, plan, triage
from rco.core import build, diff, fixture, forest
from rco.core.forest_model import Forest
from rco.core.output import Exit, UsageError
from rco.measure import baseline, bypass, metrics


# --- diff: rco diff routes to core.diff.


def test_diff_is_core_diff(repo, via_cli, direct):
    root, base, head = repo
    assert via_cli("diff", "--repo", str(root), base, head) == direct(diff.diff(root, base, head, None))


# --- affected: rco affected routes to ci.affected with rco.toml's ignores.


def test_affected_is_ci_affected(repo, via_cli, direct):
    root, base, head = repo
    want = affected.AffectedReport(affected.affected(root, base, head, None, ()), False)
    assert via_cli("affected", "--repo", str(root), base, head) == direct(want)


# --- init: rco init refuses flag pairs that cannot go together, then runs rco.init.


def test_init_refuses_hooks_with_remove_hooks(repo):
    root, _, _ = repo
    assert cli.main(["init", "--repo", str(root), "--hooks", "--remove-hooks"]) == Exit.USAGE


def test_init_refuses_metrics_without_ci(repo):
    root, _, _ = repo
    assert cli.main(["init", "--repo", str(root), "--no-ci", "--metrics"]) == Exit.USAGE


def test_init_writes_the_config(repo):
    root, _, _ = repo
    assert cli.main(["init", "--repo", str(root), "--no-ci"]) == Exit.OK
    assert (root / "rco.toml").is_file()


# --- verify: rco verify routes the map at a commit and the captures to ci.live.


def test_live_is_ci_live(repo, tmp_path, via_cli, direct):
    root, _, head = repo
    schema = tmp_path / "schema.sql"
    schema.write_text("CREATE TABLE t (id int);\n", encoding="utf-8")
    want = live.live(build.build_map(root, head), str(schema), None, [])
    assert via_cli("verify", "--repo", str(root), "--schema", str(schema)) == direct(want)


def test_live_with_no_captures_is_a_usage_error(repo):
    root, _, _ = repo
    assert cli.main(["verify", "--repo", str(root)]) == Exit.USAGE


# --- forest: rco forest routes to core.forest, and an empty repo gives an empty Forest.


def test_forest_is_build_forest(repo, via_cli, direct):
    root, _, head = repo
    assert via_cli("forest", "--repo", str(root)) == direct(forest.ForestReport(forest.build_forest(root, head)))


def test_forest_of_a_repo_with_no_commit(tmp_path, via_cli, direct):
    empty = tmp_path / "empty"
    empty.mkdir()
    fixture.git(empty, "init", "-q")
    assert via_cli("forest", "--repo", str(empty)) == direct(forest.ForestReport(Forest("HEAD", ())))


# --- baseline: rco baseline routes to measure.baseline with the token counter.


def test_baseline_is_measure_baseline(repo, via_cli, direct):
    root, _, _ = repo
    name, count = metrics.counter()
    want = baseline.baseline(root, 10, 50, count, name, since=None)
    assert via_cli("baseline", "--repo", str(root)) == direct(want)


# --- pin, drift, check and contract: usage errors (card 1398); no aliases.


def test_pin_drift_check_and_contract_are_usage_errors(repo, capsys):
    root, _, _ = repo
    cases = (
        ["pin", "--repo", str(root), "--for", "pkg/a.py"],
        ["drift", "x.json", "--repo", str(root)],
        ["check", "--repo", str(root)],
        ["check", "--selftest"],
        ["contract", "--repo", str(root), "--for", "pkg/a.py"],
        ["contract", "--check"],
    )
    for argv in cases:
        assert cli.main(argv) == Exit.USAGE, argv
        err = capsys.readouterr().err
        assert "invalid choice" in err, (argv, err)


# --- merge-check: default routes to ci.triage.merge_check; --order to ci.plan.


def test_merge_check_is_ci_merge_check(repo, via_cli, direct):
    root, base, _ = repo
    fixture.git(root, "branch", "other", base)
    assert via_cli("merge-check", "other", "--onto", "main", "--repo", str(root)) == \
        direct(triage.merge_check(root, ["other"], "main", None, None))


def test_merge_check_order_is_ci_plan(repo, via_cli, direct):
    root, base, _ = repo
    fixture.git(root, "branch", "other", base)
    assert via_cli("merge-check", "--order", "main", "other", "--repo", str(root)) == \
        direct(plan.plan(root, ["main", "other"], None))


# --- metrics measure / summary: usage errors (card 1396); no aliases.


def test_metrics_measure_and_summary_are_usage_errors(repo, capsys):
    root, base, head = repo
    assert cli.main(["metrics", "measure", "--repo", str(root), "--base", base, "--head", head,
                     "--pr", "1"]) == Exit.USAGE
    assert "invalid choice" in capsys.readouterr().err
    assert cli.main(["metrics", "summary", str(root)]) == Exit.USAGE
    assert "invalid choice" in capsys.readouterr().err


# --- metrics bypass: rco metrics bypass refuses flags that cannot go together.


@pytest.mark.parametrize("base,days,window", [("x", 3, 0), (None, 0, 0), (None, None, -1)])
def test_check_window_refuses(base, days, window):
    with pytest.raises(UsageError):
        bypass.check_window(base, days, window)


def test_bypass_is_measure_bypass(repo, tmp_path, via_cli, direct):
    root, base, _ = repo
    (root / ".rco").mkdir()
    assert cli.main(["map", "--repo", str(root)]) == Exit.OK  # writes one events line
    ev = root / ".rco" / "events.jsonl"
    found, bad = bypass.read_events(ev)
    want = bypass.bypass(root, found, bypass.code_commits(root, base, 14), 240 * 60, bad, False)
    assert via_cli("metrics", "bypass", "--repo", str(root), "--base", base, "--events", str(ev)) == direct(want)


def test_bypass_usage_error(repo):
    root, _, _ = repo
    assert cli.main(["metrics", "bypass", "--repo", str(root), "--days", "0"]) == Exit.USAGE


# --- metrics check: rco metrics check routes to measure.metrics.check_file.


def test_metrics_check_is_check_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # the events line goes to the cwd's repo: never this checkout's
    missing = tmp_path / "rco-metrics.json"
    assert cli.main(["metrics", "check", str(missing)]) == int(metrics.check_file(missing))
