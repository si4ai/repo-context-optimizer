"""The report commands (rco.commands.reports): each routes its arguments to the module that does the work."""
import pytest

from rco import cli
from rco.ci import affected, live, pin, plan, triage
from rco.core import build, canon, diff, fixture, forest
from rco.core.forest_model import DEFAULT_BUDGET, Forest
from rco.core.output import Exit, UsageError
from rco.measure import bypass, metrics, replay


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


# --- live: rco live routes the map at a commit and the captures to ci.live.


def test_live_is_ci_live(repo, tmp_path, via_cli, direct):
    root, _, head = repo
    schema = tmp_path / "schema.sql"
    schema.write_text("CREATE TABLE t (id int);\n", encoding="utf-8")
    want = live.live(build.build_map(root, head), str(schema), None, [])
    assert via_cli("live", "--repo", str(root), "--schema", str(schema)) == direct(want)


def test_live_with_no_captures_is_a_usage_error(repo):
    root, _, _ = repo
    assert cli.main(["live", "--repo", str(root)]) == Exit.USAGE


# --- forest: rco forest routes to core.forest, and an empty repo gives an empty Forest.


def test_forest_is_build_forest(repo, via_cli, direct):
    root, _, head = repo
    assert via_cli("forest", "--repo", str(root)) == direct(forest.ForestReport(forest.build_forest(root, head)))


def test_forest_of_a_repo_with_no_commit(tmp_path, via_cli, direct):
    empty = tmp_path / "empty"
    empty.mkdir()
    fixture.git(empty, "init", "-q")
    assert via_cli("forest", "--repo", str(empty)) == direct(forest.ForestReport(Forest("HEAD", ())))


# --- replay: rco replay routes to measure.replay with the token counter.


def test_replay_is_measure_replay(repo, via_cli, direct):
    root, _, _ = repo
    name, count = metrics.counter()
    want = replay.replay(root, 10, DEFAULT_BUDGET, 50, count, name, since=None)
    assert via_cli("replay", "--repo", str(root)) == direct(want)


# --- pin: rco pin routes the --for files to ci.pin.


def test_pin_is_make_pin(repo, via_cli, direct):
    root, _, head = repo
    assert via_cli("pin", "--repo", str(root), "--for", "pkg/a.py") == direct(pin.make_pin(root, head, ["pkg/a.py"]))


# --- drift: rco drift routes the pin files to ci.pin.drift.


def test_drift_after_a_change_is_pin_drift(repo, tmp_path, via_cli, direct):
    root, base, head = repo
    f = tmp_path / "a.json"
    f.write_bytes(canon.canonical_json(pin.make_pin(root, base, ["pkg/a.py"]).to_obj()))
    assert via_cli("drift", str(f), "--repo", str(root)) == direct(pin.drift(root, [f], head))


# --- plan: rco plan routes the branches to ci.plan.


def test_plan_is_ci_plan(repo, via_cli, direct):
    root, base, _ = repo
    fixture.git(root, "branch", "other", base)
    assert via_cli("plan", "main", "other", "--repo", str(root)) == direct(plan.plan(root, ["main", "other"], None))


# --- triage: rco triage routes to ci.triage.


def test_triage_is_ci_triage(repo, via_cli, direct):
    root, base, _ = repo
    fixture.git(root, "branch", "other", base)
    assert via_cli("triage", "other", "--onto", "main", "--repo", str(root)) == \
        direct(triage.triage(root, ["other"], "main"))


# --- notice: rco notice routes to ci.triage.notice.


def test_notice_is_triage_notice(repo, via_cli, direct):
    root, base, _ = repo
    fixture.git(root, "branch", "other", base)
    got = via_cli("notice", "other", "--base", base, "--head", "main", "--repo", str(root))
    assert got == direct(triage.notice(root, base, "main", ["other"]))


# --- metrics summary: rco metrics summary routes to measure.metrics.summarize; --json means --format json.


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


# --- metrics bypass: rco metrics bypass refuses flags that cannot go together.


@pytest.mark.parametrize("base,days,window", [("x", 3, 0), (None, 0, 0), (None, None, -1)])
def test_check_window_refuses(base, days, window):
    with pytest.raises(UsageError):
        bypass.check_window(base, days, window)


def test_bypass_is_measure_bypass(repo, tmp_path, via_cli, direct):
    root, base, _ = repo
    (root / ".rco").mkdir()
    assert cli.main(["pack", "--repo", str(root)]) == Exit.OK  # writes one events line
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
