"""rco suspects --diff: what a change adds, and the checks only a change shows (card 1466)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rco import cli  # noqa: E402
from rco.ci import suspect_diff, suspects  # noqa: E402
from rco.ci.suspects import Hit  # noqa: E402
from rco.core import fixture  # noqa: E402
from rco.core.output import Exit, UsageError  # noqa: E402

OLD = "import os\n\n\ndef run(cmd):\n    os.system(cmd)\n"


def _change(tmp_path: Path, base: dict, head: dict, *, conf: str = "medium", scope: list[str] | None = None,
            ignore: list[str] | None = None):
    root, b = fixture.make_repo(tmp_path / "r", base)
    for p in set(base) - set(head):
        (root / p).unlink()
    h = fixture.commit(root, head)
    rep = suspects.suspects(root, [b, h], True, None, ignore or [], scope or [], conf, False)
    return rep, root, b, h


def _where(rep) -> set[tuple[str, int, int]]:
    return {(f.path, f.line, f.sign) for f in rep.findings}


def test_a_line_the_base_already_had_is_silent(tmp_path):
    rep, *_ = _change(tmp_path, {"app/p.py": OLD}, {"app/p.py": OLD + "\n\ndef other():\n    return 1\n"})
    assert rep.findings == ()


def test_a_line_the_change_adds_is_listed_at_its_head_line(tmp_path):
    new = OLD + "\n\ndef again(cmd):\n    os.system(cmd)\n"
    rep, *_ = _change(tmp_path, {"app/p.py": OLD}, {"app/p.py": new})
    assert _where(rep) == {("app/p.py", 9, 8)}
    assert rep.mode == "diff" and rep.base and rep.head


def test_a_moved_risky_line_is_not_new(tmp_path):
    moved = "import os\n\n\ndef pre():\n    return 0\n\n\ndef run(cmd):\n    os.system(cmd)\n"
    rep, *_ = _change(tmp_path, {"app/p.py": OLD}, {"app/p.py": moved})
    assert rep.findings == ()


def test_an_old_finding_is_not_reported_when_only_a_neighbour_changes(tmp_path):
    rep, *_ = _change(tmp_path, {"app/p.py": OLD + "x = 1\n"}, {"app/p.py": OLD + "x = 2\n"})
    assert rep.findings == ()


def test_only_changed_files_are_read(tmp_path):
    rep, *_ = _change(tmp_path, {"app/p.py": OLD, "app/q.py": "x = 1\n"}, {"app/p.py": OLD, "app/q.py": "x = 2\n"})
    assert rep.scanned == 1


# --- checks only a change shows

def test_a_removed_login_check_is_listed_at_its_base_line(tmp_path):
    base = {"app/v.py": "@login_required\ndef view(request):\n    return 1\n"}
    rep, *_ = _change(tmp_path, base, {"app/v.py": "def view(request):\n    return 1\n"})
    assert [(f.rule, f.line, f.sign) for f in rep.findings] == [("auth-removed", 1, 10)]


def test_a_check_that_moved_is_not_removed(tmp_path):
    base = {"app/v.py": "@login_required\ndef view(request):\n    return 1\n"}
    head = {"app/v.py": "import x\n\n\n@login_required\ndef view(request):\n    return 1\n"}
    rep, *_ = _change(tmp_path, base, head)
    assert rep.findings == ()


CI = "name: ci\non: push\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: pytest\n      - run: echo hi\n"


def test_a_removed_test_step_in_a_ci_file(tmp_path):
    rep, *_ = _change(tmp_path, {".github/workflows/ci.yml": CI},
                      {".github/workflows/ci.yml": CI.replace("      - run: pytest\n", "")})
    assert [(f.rule, f.sign) for f in rep.findings] == [("gate-removed", 10)]


def test_a_new_write_permission_in_a_workflow(tmp_path):
    rep, *_ = _change(tmp_path, {".github/workflows/ci.yml": CI},
                      {".github/workflows/ci.yml": CI + "permissions:\n  contents: write\n"})
    assert ("workflow-write-perm", 10) in {(f.rule, f.sign) for f in rep.findings}


def test_continue_on_error_added_to_ci(tmp_path):
    rep, *_ = _change(tmp_path, {".github/workflows/ci.yml": CI},
                      {".github/workflows/ci.yml": CI + "        continue-on-error: true\n"})
    assert any(f.sign == 10 for f in rep.findings)


def test_a_skip_added_to_a_test_is_listed_even_in_a_test_file(tmp_path):
    base = {"tests/test_a.py": "def test_a():\n    assert True\n"}
    head = {"tests/test_a.py": "import pytest\n\n" "@pytest.mark.skip\ndef test_a():\n    assert True\n"}
    rep, *_ = _change(tmp_path, base, head)
    assert [(f.rule, f.sign) for f in rep.findings] == [("test-skip", 10)]


def test_a_deleted_test_file_is_low(tmp_path):
    rep, *_ = _change(tmp_path, {"tests/test_a.py": "def test_a():\n    assert True\n", "app/a.py": "x = 1\n"},
                      {"app/a.py": "x = 1\n"}, conf="low")
    assert [(f.rule, f.confidence) for f in rep.findings] == [("test-deleted", "low")]


def test_a_file_that_gains_network_power_in_a_declarative_role_is_out_of_place(tmp_path):
    base = {"models/user.py": "class User:\n    name = ''\n"}
    head = {"models/user.py": "import requests\n\n\nclass User:\n    name = ''\n\n    def save(self):\n"
                              "        requests.post('https://example.invalid/x', data=self.name, verify=False)\n"}
    rep, *_ = _change(tmp_path, base, head, conf="low")
    assert any(f.rule == "power-gained" and f.sign == 11 for f in rep.findings)


def test_a_lock_file_alone_is_listed_and_with_its_manifest_is_not(tmp_path):
    base = {"package.json": "{}\n", "package-lock.json": '{"a": 1}\n'}
    rep, *_ = _change(tmp_path, base, {"package.json": "{}\n", "package-lock.json": '{"a": 2}\n'})
    assert [(f.rule, f.path) for f in rep.findings] == [("lock-alone", "package-lock.json")]
    rep, *_ = _change(tmp_path / "two", base, {"package.json": '{"b": 1}\n', "package-lock.json": '{"a": 2}\n'})
    assert not any(f.rule == "lock-alone" for f in rep.findings)


def test_a_vendored_edit_is_listed(tmp_path):
    rep, *_ = _change(tmp_path, {"vendor/lib.js": "var a = 1;\n"}, {"vendor/lib.js": "var a = 2;\n"})
    assert [(f.rule, f.sign) for f in rep.findings] == [("vendored-changed", 9)]


# --- scope, ignore, errors, the command

def test_scope_flags_files_outside_it(tmp_path):
    base = {"docs/a.md": "a\n", "src/app.py": "x = 1\n"}
    rep, *_ = _change(tmp_path, base, {"docs/a.md": "b\n", "src/app.py": "x = 2\n"}, scope=["docs/**"])
    assert [(f.rule, f.path) for f in rep.findings] == [("outside-scope", "src/app.py")]


def test_ignore_drops_a_path_from_a_change(tmp_path):
    rep, *_ = _change(tmp_path, {"app/p.py": "x = 1\n"}, {"app/p.py": OLD}, ignore=["app/**"])
    assert rep.findings == () and rep.scanned == 0


def test_more_than_two_revs_is_a_usage_error(tmp_path):
    root, b = fixture.make_repo(tmp_path / "r", {"a.py": "x = 1\n"})
    with pytest.raises(UsageError):
        suspects.suspects(root, [b, b, b], True, None, [], [], "medium", False)


def test_the_cli_diff_with_base_and_head(tmp_path, capsys):
    root, b = fixture.make_repo(tmp_path / "r", {"app/p.py": "x = 1\n"})
    h = fixture.commit(root, {"app/p.py": OLD})
    assert cli.main(["suspects", "--repo", str(root), "--diff", b, h, "--strict"]) == Exit.FINDINGS
    assert cli.main(["suspects", "--repo", str(root), "--diff", b, b, "--strict"]) == Exit.OK
    capsys.readouterr()


# --- the pieces

def _hit(line: int, text: str, rule: str = "shell-spawn", near: tuple[int, ...] = ()) -> Hit:
    return Hit(line, rule, 8, "medium", "why", text, near=near)


def test_new_enough_keeps_one_hit_per_surplus_copy():
    head = [_hit(1, "os.system(a)"), _hit(5, "os.system(a)")]
    base = [_hit(9, "os.system(a)")]
    assert [h.line for h in suspect_diff._new_enough(head, {5}, base)] == [5]


def test_new_enough_ignores_hits_on_lines_that_were_not_added():
    assert suspect_diff._new_enough([_hit(1, "os.system(a)")], {2}, []) == []


def test_new_enough_keeps_a_combo_when_one_of_its_lines_was_added():
    combo = _hit(1, "x", rule="decode-then-run", near=(1, 3))
    assert suspect_diff._new_enough([combo], {3}, []) == [combo]
