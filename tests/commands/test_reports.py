"""The report commands (rco.commands.reports): each routes its arguments to the module that does the work."""
from rco import cli
from rco.ci import affected, live, plan, triage
from rco.core import build, diff, fixture, forest
from rco.core.forest_model import Forest
from rco.core.output import Exit
from rco.measure import baseline, metrics


# --- diff: rco diff routes to core.diff.


def test_diff_is_core_diff(repo, via_cli, direct):
    root, base, head = repo
    assert via_cli("diff", "--repo", str(root), base, head) == direct(diff.diff(root, base, head, None))


# --- tests: rco tests routes to ci.affected with rco.toml's ignores.


def test_affected_is_ci_affected(repo, via_cli, direct):
    root, base, head = repo
    want = affected.AffectedReport(affected.affected(root, base, head, None, ()), False)
    assert via_cli("tests", "--repo", str(root), base, head) == direct(want)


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


# --- metrics: the command group is a usage error (card 1399); no aliases.


def test_metrics_and_every_subcommand_are_usage_errors(repo, capsys):
    root, base, head = repo
    missing = root / "rco-metrics.json"
    cases = (
        ["metrics"],
        ["metrics", "measure", "--repo", str(root), "--base", base, "--head", head, "--pr", "1"],
        ["metrics", "summary", str(root)],
        ["metrics", "bypass", "--repo", str(root), "--base", base],
        ["metrics", "check", str(missing)],
    )
    for argv in cases:
        assert cli.main(argv) == Exit.USAGE, argv
        err = capsys.readouterr().err
        assert "invalid choice" in err and "metrics" in err, (argv, err)


# --- suspects: rco suspects routes its arguments to ci.suspects.

def test_suspects_is_ci_suspects(repo, via_cli, direct):
    from rco.ci import suspects
    root, _, _ = repo
    want = suspects.suspects(root, [], False, None, [], [], "medium", False)
    assert via_cli("suspects", "--repo", str(root)) == direct(want)


def test_suspects_diff_routes_both_revs(repo, via_cli, direct):
    from rco.ci import suspects
    root, base, head = repo
    want = suspects.suspects(root, [base, head], True, None, [], [], "medium", False)
    assert via_cli("suspects", "--repo", str(root), "--diff", base, head) == direct(want)


def test_suspects_refuses_scope_without_diff(repo):
    root, _, _ = repo
    assert cli.main(["suspects", "--repo", str(root), "--scope", "pkg/**"]) == Exit.USAGE
