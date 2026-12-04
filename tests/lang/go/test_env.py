"""Go's leftovers from the 0.2.0 env work (card 1439, envcheck G3 and G4).

G3: go.mod requires a module and no go.sum is on disk, so `go list -m all`
fails. The modules the packages use (`go list -deps -test`) key it then; when
that fails too, the set is unknown: not detected, the tests run. G4: `go test -tags x` or `-race` typed on a command line is not in
the environment and not in the tree; rco cannot see it. These tests pin both
limits and the workarounds the guide names: GOFLAGS, the matrix leg, and a
test command kept in the tree (a workflow or Makefile change runs every test).
"""
from __future__ import annotations

from pathlib import Path

from rco.ci import env, passed
from rco.ci.affected import affected, is_infra
from tests.ci.test_passed import git, write

ROOT = Path(__file__).resolve().parents[3]
GO = {"go.mod": "module demo\n\ngo 1.21\n\nrequire golang.org/x/text v0.3.0\n",
      "a.go": "package demo\nfunc F() int { return 1 }\n",
      "a_test.go": "package demo\nimport \"testing\"\nfunc TestF(t *testing.T) {}\n"}


def fake_go(monkeypatch, listed: bytes | None, used: bytes | None = None) -> None:
    """`go version` and `go env` answer; `go list -m all` gives LISTED and
    `go list -deps -test` gives USED (None: it fails)."""
    def run(argv, cwd):
        if argv[0] != "go":
            return None
        if argv[1:3] == ["list", "-m"]:
            return listed
        if argv[1:3] == ["list", "-deps"]:
            return used
        return ("go1.27.3 " + " ".join(argv[1:]) + " " + env.os.environ.get("GOFLAGS", "")).encode()
    monkeypatch.setattr(env, "_run", run)


def repo_with(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    return repo, write(repo, files, "go")


def test_g3_no_go_sum_and_neither_list_answers_is_not_detected_and_runs(tmp_path, monkeypatch):
    repo, c = repo_with(tmp_path, GO)
    fake_go(monkeypatch, None, None)  # missing go.sum entry for module providing package
    e = env.detect(repo, c)
    assert "lock:go" in e.undetected and e.digest is None
    rec = passed.record(repo, c)
    assert rec.env == "none"
    assert affected(repo, c, c, passed=[rec.name()]).passed.mode == "full"


def test_g3_no_go_sum_keys_the_modules_the_packages_use(tmp_path, monkeypatch):
    repo, c = repo_with(tmp_path, GO)
    fake_go(monkeypatch, None, b"demo \ndemo \n\0")  # nothing imports golang.org/x/text
    rec = passed.record(repo, c)
    assert rec.env != "none"
    assert affected(repo, c, c, passed=[rec.name()]).passed.mode == "skip"
    fake_go(monkeypatch, None, b"demo \ngolang.org/x/text v0.3.0\n\0")
    assert affected(repo, c, c, passed=[rec.name()]).passed.mode == "full"


def test_a_local_replacement_outside_the_tree_is_read(tmp_path, monkeypatch):
    from rco.lang.go.env import installed
    top, sib = tmp_path / "repo", tmp_path / "text"
    top.mkdir()
    sib.mkdir()
    (sib / "a.go").write_text("package text\n")
    listed = b"demo\ngolang.org/x/text v0.3.0 => ../text\n"
    before = installed(top, lambda argv: listed)
    assert b"dir " + str(sib.resolve()).encode() in before
    (sib / "a.go").write_text("package text // edited\n")
    assert installed(top, lambda argv: listed) != before
    inside = b"demo\ngolang.org/x/text v0.3.0 => ./third\n"
    (top / "third").mkdir()
    assert b"dir " not in installed(top, lambda argv: inside)  # the tree keys it


def test_g3b_go_sum_on_disk_but_not_in_git_lists_the_set(tmp_path, monkeypatch):
    repo, c = repo_with(tmp_path, {**GO, ".gitignore": "go.sum\n"})
    fake_go(monkeypatch, b"demo\ngolang.org/x/text v0.3.0\n")
    rec = passed.record(repo, c).name()
    assert affected(repo, c, c, passed=[rec]).passed.mode == "skip"
    fake_go(monkeypatch, b"demo\ngolang.org/x/text v0.3.8\n")
    assert affected(repo, c, c, passed=[rec]).passed.mode == "full"


def test_g4_flags_typed_on_a_command_line_are_not_seen(tmp_path, monkeypatch):
    """The documented limit: `go test -race` typed by hand changes nothing rco reads,
    so the same tree and environment skip. The workarounds below do not."""
    repo, c = repo_with(tmp_path, {**GO, "go.sum": "x\n"})
    fake_go(monkeypatch, None)  # go.sum in the tree keys the set; go list is not run
    monkeypatch.delenv("GOFLAGS", raising=False)
    monkeypatch.delenv("RCO_TESTS_LEG", raising=False)
    rec = passed.record(repo, c).name()
    assert affected(repo, c, c, passed=[rec]).passed.mode == "skip"  # the limit, pinned
    monkeypatch.setenv("GOFLAGS", "-race")  # workaround 1: the flag through GOFLAGS
    assert affected(repo, c, c, passed=[rec]).passed.mode == "full"
    monkeypatch.delenv("GOFLAGS")
    monkeypatch.setenv("RCO_TESTS_LEG", '{"race": true}')  # workaround 2: a matrix key
    assert affected(repo, c, c, passed=[rec]).passed.mode == "full"


def test_g4_a_test_command_kept_in_the_tree_runs_every_test_when_it_changes():
    # workaround 3: the command line lives in a workflow or Makefile the tree keeps
    assert is_infra(".github/workflows/test.yml") and is_infra("Makefile")


def test_g4_the_guide_names_the_limit_and_the_workarounds():
    text = (ROOT / "docs/guide/test-environments.md").read_text(encoding="utf-8")
    assert "Go build tags and `go test -race`" in text
    assert "`GOFLAGS=-race`" in text and "(card 1439)" in text
