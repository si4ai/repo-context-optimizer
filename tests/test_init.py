"""rco init: config, CI workflow and post-merge hook, never overwriting."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from rco import cli
from rco.core import config, fixture, modules
from rco.init import AGENTS_FILE, HOOK_MARK, WORKFLOW, init, workflow_text
from rco.core.output import Exit


def _repo(tmp_path):
    return fixture.make_repo(tmp_path / "r", {"pkg/a.py": "def f():\n    pass\n"})


def test_init_writes_once_and_keeps_existing(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    assert cli.main(["init", "--repo", str(repo), "--format", "json"]) == Exit.OK
    steps = json.loads(capsys.readouterr().out)["steps"]
    assert [(s["path"], s["action"]) for s in steps] == [("rco.toml", "wrote"), (WORKFLOW, "wrote")]
    first = (repo / WORKFLOW).read_bytes()
    assert config.load(repo) == config.Config(top=config.worktree_top(repo))  # all commented
    assert modules.layout_from({"rco.toml": (repo / "rco.toml").read_bytes()}).notes == ()
    (repo / "rco.toml").write_text('backend = "sqlite"\n')
    rep = init(repo)
    assert [s.action for s in rep.steps] == ["kept", "kept"]
    assert (repo / "rco.toml").read_text() == 'backend = "sqlite"\n'
    assert (repo / WORKFLOW).read_bytes() == first


def test_workflow_is_stable_and_names_the_branch():
    a = workflow_text("trunk")
    assert a == workflow_text("trunk")
    assert "      - trunk\n" in a and "rco-trunk-" in a
    assert "${{ github.sha }}" in a and "{{{" not in a
    for line in a.splitlines():
        if "uses:" in line:
            assert "@" in line and len(line.split("@")[1].split()[0]) == 40  # pinned to a SHA


def test_hook_install_keep_and_remove_only_touches_ours(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    assert cli.main(["init", "--repo", str(repo), "--no-config", "--no-ci", "--hooks"]) == Exit.OK
    hook = repo / ".git" / "hooks" / "post-merge"
    assert HOOK_MARK in hook.read_text() and os.access(hook, os.X_OK)
    assert [s.action for s in init(repo, False, False, hooks=True).steps] == ["kept"]
    assert [s.action for s in init(repo, False, False, remove_hooks=True).steps] == ["removed"]
    assert not hook.exists()
    hook.write_text("#!/bin/sh\necho mine\n")
    rep = init(repo, False, False, hooks=True)
    assert rep.steps[0].action == "kept" and "another" in rep.steps[0].detail
    assert init(repo, False, False, remove_hooks=True).steps[0].action == "kept"
    assert hook.read_text() == "#!/bin/sh\necho mine\n"
    assert cli.main(["init", "--repo", str(repo), "--hooks", "--remove-hooks"]) == Exit.USAGE


def test_hooks_rewrites_the_old_update_line_in_rcos_own_hook_only(tmp_path, capsys):
    # card 1403: a hook from an older `rco init --hooks` ran `rco update`, now a usage error.
    from rco.init import HOOK_TEXT
    repo, _ = _repo(tmp_path)
    hook = repo / ".git" / "hooks" / "post-merge"
    old_run = '(rco update --name "$branch" >/dev/null 2>&1 &)'
    new_run = '(rco map --preload --name "$branch" >/dev/null 2>&1 &)'
    assert new_run in HOOK_TEXT
    old = HOOK_TEXT.replace(new_run, old_run) + "echo added by hand\n"
    hook.write_text(old, newline="\n")
    rep = init(repo, False, False, hooks=True)
    assert [(s.action, s.detail) for s in rep.steps] == [("updated", "rco's hook now runs `rco map --preload`")]
    assert hook.read_text() == HOOK_TEXT + "echo added by hand\n"  # only the run line changed
    assert [s.action for s in init(repo, False, False, hooks=True).steps] == ["kept"]  # idempotent
    foreign = "#!/bin/sh\n" + old_run + "\n"  # the same line, but no rco marker: not ours
    hook.write_text(foreign, newline="\n")
    assert init(repo, False, False, hooks=True).steps[0].action == "kept"
    assert hook.read_text() == foreign


@pytest.mark.skipif(shutil.which("sh") is None, reason="no sh to run the hook")
def test_hook_exits_0_without_rco_on_path(tmp_path):
    repo, sha = _repo(tmp_path)
    init(repo, False, False, hooks=True)
    empty = tmp_path / "empty-path"
    empty.mkdir()  # PATH with no rco on it, on any OS
    p = subprocess.run([shutil.which("sh"), str(repo / ".git" / "hooks" / "post-merge")], cwd=repo,
                       env={**os.environ, "PATH": str(empty)}, capture_output=True)
    assert p.returncode == 0


def test_hook_honours_core_hooks_path(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    fixture.git(repo, "config", "core.hooksPath", ".githooks")
    rep = init(repo, False, False, hooks=True)
    assert rep.steps[0].path == ".githooks/post-merge" and (repo / ".githooks/post-merge").exists()


def test_workflow_runs_merge_check_on_the_other_open_prs_with_read_access_to_prs():
    a = workflow_text("main")
    assert "  pull-requests: read\n" in a
    assert 'gh api --paginate "repos/$GITHUB_REPOSITORY/pulls?state=open&per_page=100"' in a
    assert '"+refs/pull/$n/head:refs/remotes/pr/$n"' in a
    assert 'run rco merge-check $refs --onto "$PR_BASE" --base "$base" --head "$PR_HEAD"' in a
    assert "notice_report" not in a
    for var in ("GH_TOKEN", "EVENT_NAME", "PR_NUMBER", "PR_BASE", "PR_BASE_REF", "PR_HEAD"):
        assert f"          {var}: ${{{{ " in a, var
    assert "ci/notice_report.sh" not in a and "ci/notice_heads.py" not in a


def test_default_workflow_does_not_upload_metrics():
    a = workflow_text("main")
    assert a == workflow_text("main", metrics=False)
    assert "rco-metrics.json" not in a
    assert "upload-artifact" not in a
    assert "rco metrics" not in a


def test_metrics_workflow_writes_and_uploads_the_artifact():
    a = workflow_text("main", metrics=True)
    assert "rco baseline --pr" in a and "rco pack" not in a
    assert "rco metrics measure" not in a
    assert "rco metrics check" not in a
    assert "rco metrics" not in a
    assert "--out rco-report/rco-metrics.json" in a
    assert "name: rco-report" in a
    assert "path: rco-report/" in a
    assert "if-no-files-found: error" in a
    assert "python3 -c" not in a
    assert 'GH_TOKEN: ${{ github.token }}' in a
    assert "PR_NUMBER" in a and "PR_BASE" in a and "PR_HEAD" in a
    for line in a.splitlines():
        if "uses:" in line:
            sha = line.split("@")[1].split()[0]
            assert len(sha) == 40, line
    # default contract steps are still present
    assert "run rco merge-check $refs" in a
    assert "rco map --preload --name" in a


def test_init_metrics_flag_writes_the_opt_in_workflow(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    assert cli.main(["init", "--repo", str(repo), "--no-config", "--metrics",
                     "--format", "json"]) == Exit.OK
    steps = json.loads(capsys.readouterr().out)["steps"]
    assert steps[0]["path"] == WORKFLOW and steps[0]["action"] == "wrote"
    text = (repo / WORKFLOW).read_text()
    assert "rco-report/rco-metrics.json" in text
    assert workflow_text("main", metrics=True) == text or "rco-metrics.json" in text
    # a second init keeps the file
    assert [s.action for s in init(repo, False, True, metrics=True).steps] == ["kept"]
    assert cli.main(["init", "--repo", str(repo), "--no-config", "--no-ci",
                     "--metrics"]) == Exit.USAGE


def _yaml_module():
    """PyYAML from the test extra. Skip when this environment lacks it.

    CI installs the extra (pyyaml==6.0.3). This helper must never
    download packages.
    """
    try:
        import yaml
        return yaml
    except ImportError:
        pytest.skip("pyyaml is not importable; install the test extra (pyyaml==6.0.3)")


def test_init_tests_never_call_pip():
    """card 1306: the suite stays hermetic; yaml comes from the test extra."""
    src = Path(__file__).read_text(encoding="utf-8")
    start = src.index("def _yaml_module():")
    end = src.index("\ndef ", start + 1)
    assert "pip" not in src[start:end]


def test_init_workflows_parse_as_yaml():
    """both default and --metrics rco.yml workflows parse as YAML."""
    yaml = _yaml_module()

    lint = shutil.which("actionlint")
    for metrics in (False, True):
        text = workflow_text("main", metrics=metrics)
        data = yaml.safe_load(text)
        assert data["name"] == "rco"
        steps = data["jobs"]["rco"]["steps"]
        runs = [s.get("run", "") for s in steps if isinstance(s, dict)]
        assert any("rco diff" in r and "rco tests" in r for r in runs)
        if metrics:
            assert any("rco baseline --pr" in r for r in runs)
            assert all("rco metrics" not in r for r in runs)
            assert all("rco metrics measure" not in r for r in runs)
            assert all("python3 -c" not in r for r in runs)
        else:
            assert all("rco metrics" not in r for r in runs)
            assert all("rco map" not in r or "rco map --preload" in r for r in runs)
        if lint:
            proc = subprocess.run(
                [lint, "-"], input=text, text=True, capture_output=True)
            err = (proc.stderr or "") + (proc.stdout or "")
            assert proc.returncode == 0, err


# ---- rco init --agents (card 1316) --------------------------------------------

from rco.init import (AGENT_BEGIN, AGENT_BLOCK, AGENT_END, CURSOR_ENV, agent_block,  # noqa: E402
                      cursor_install_line)


def _agents(repo, capsys=None):
    rep = init(repo, config=False, ci=False, agents=True)
    return {s.path: (s.action, s.detail) for s in rep.steps}


def _strip_block(data: bytes, nl: bytes) -> bytes:
    """The file with rco's block and its one separating blank line removed."""
    begin = data.index(AGENT_BEGIN.encode())
    end = data.index(AGENT_END.encode(), begin) + len(AGENT_END) + len(nl)
    if data[end:end + len(nl)] == nl:
        end += len(nl)
    return data[:begin] + data[end:]


def test_agents_report_includes_block_tokens(tmp_path, capsys):
    from rco.core.forest_model import estimate_tokens, token_method
    repo, _ = _repo(tmp_path)
    want = estimate_tokens(agent_block(AGENT_BLOCK))
    method = token_method()
    rep = init(repo, config=False, ci=False, agents=True)
    assert rep.agents_tokens == want and rep.agents_tokenizer == method
    obj = rep.to_obj()
    assert obj["agents_tokens"] == want and obj["agents_tokenizer"] == method
    assert f"agents block: {want} tokens ({method})" in rep.to_markdown()
    again = init(repo, config=False, ci=False, agents=True)
    assert any(s.path == "AGENTS.md" and s.action == "kept" and s.detail == "current"
               for s in again.steps)
    assert again.agents_tokens == want and again.agents_tokenizer == method
    capsys.readouterr()
    assert cli.main(["init", "--repo", str(repo), "--no-config", "--no-ci", "--agents",
                     "--format", "json"]) == Exit.OK
    out = json.loads(capsys.readouterr().out)
    assert out["agents_tokens"] == want and out["agents_tokenizer"] == method


def test_agents_tokenizer_follows_tiktoken_import(tmp_path, monkeypatch):
    """Card 1358: the reported method name follows whether tiktoken imports."""
    import sys
    import types
    import rco.core.forest_model as fm

    repo, _ = _repo(tmp_path)

    def reported(tiktoken_mod):
        monkeypatch.setattr(fm, "_enc", None)
        monkeypatch.setattr(fm, "_enc_failed", False)
        monkeypatch.setitem(sys.modules, "tiktoken", tiktoken_mod)
        return init(repo, config=False, ci=False, agents=True).agents_tokenizer

    assert reported(None) == "characters / 3.5"

    try:
        import tiktoken as real
        real.get_encoding("o200k_base")
        present = real
    except Exception:
        present = types.ModuleType("tiktoken")
        present.get_encoding = lambda name: types.SimpleNamespace(
            encode=lambda s, disallowed_special=(): s.split()
        )
    assert reported(present) == "tiktoken o200k_base"


def test_init_without_agents_omits_token_fields(tmp_path):
    repo, _ = _repo(tmp_path)
    rep = init(repo, config=True, ci=False, agents=False)
    assert rep.agents_tokens is None and rep.agents_tokenizer is None
    obj = rep.to_obj()
    assert "agents_tokens" not in obj and "agents_tokenizer" not in obj
    assert "agents block:" not in rep.to_markdown()


def test_agents_block_reruns_map_after_compaction():
    assert "- After a compaction, rerun `rco map --for FILE...` (Markdown by default) instead of rereading the files." in AGENT_BLOCK
    assert "rco pack" not in AGENT_BLOCK and "budget" not in AGENT_BLOCK


def test_agents_creates_agents_md_only(tmp_path):
    repo, _ = _repo(tmp_path)
    got = _agents(repo)
    assert got["AGENTS.md"] == ("wrote", "")
    assert (repo / "AGENTS.md").read_text() == agent_block(AGENT_BLOCK)
    for rel in ("CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md"):
        assert got[rel] == ("absent", "") and not (repo / rel).exists()
    assert ".aider.conf.yml" not in got and CURSOR_ENV not in got
    assert cli.main(["init", "--repo", str(repo), "--no-config", "--no-ci", "--agents"]) == Exit.OK


def test_agents_twice_one_block(tmp_path):
    repo, _ = _repo(tmp_path)
    (repo / "GEMINI.md").write_text("# notes\n")
    _agents(repo)
    first = {p: (repo / p).read_bytes() for p in ("AGENTS.md", "GEMINI.md")}
    again = _agents(repo)
    assert {a for a, _ in again.values() if a != "absent"} == {"kept"}
    assert again["AGENTS.md"] == ("kept", "current")
    for p, data in first.items():
        assert (repo / p).read_bytes() == data
        assert data.count(AGENT_BEGIN.encode()) == 1


def test_block_is_brought_up_to_date(tmp_path):
    repo, _ = _repo(tmp_path)
    old = f"{AGENT_BEGIN}\nold text\n{AGENT_END}\n\nmine\n"
    (repo / "AGENTS.md").write_text(old)
    assert _agents(repo)["AGENTS.md"] == ("updated", "")
    assert (repo / "AGENTS.md").read_text() == agent_block(AGENT_BLOCK) + "\nmine\n"


@pytest.mark.parametrize("nl", ["\n", "\r\n"])
def test_user_text_unchanged(tmp_path, nl):
    repo, _ = _repo(tmp_path)
    user = {"AGENTS.md": f"# rules{nl}{nl}Use tabs.{nl}",
            "CLAUDE.md": f"Be brief.{nl}",
            ".github/copilot-instructions.md": f"Keep diffs small.{nl}"}
    for rel, text in user.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(text.encode())
    got = _agents(repo)
    for rel, text in user.items():
        assert got[rel] == ("added", ""), rel
        data = (repo / rel).read_bytes()
        assert data.startswith(AGENT_BEGIN.encode())
        assert _strip_block(data, nl.encode()) == text.encode(), rel
        if nl == "\r\n":
            assert b"\n" not in data.replace(b"\r\n", b"")  # no bare LF added
    claude = (repo / "CLAUDE.md").read_bytes().decode()
    assert claude.startswith(f"{AGENT_BEGIN}{nl}@AGENTS.md{nl}{AGENT_END}{nl}")


def test_unterminated_block_untouched(tmp_path):
    repo, _ = _repo(tmp_path)
    text = f"intro\n{AGENT_BEGIN}\nhalf a block\n"
    (repo / "AGENTS.md").write_text(text)
    assert _agents(repo)["AGENTS.md"] == ("kept", "unterminated rco block")
    assert (repo / "AGENTS.md").read_text() == text


def test_frontmatter_stays_first(tmp_path):
    repo, _ = _repo(tmp_path)
    text = "---\ntitle: rules\n---\n# rules\n"
    (repo / "AGENTS.md").write_text(text)
    _agents(repo)
    data = (repo / "AGENTS.md").read_text()
    assert data.startswith("---\ntitle: rules\n---\n" + AGENT_BEGIN)
    assert _strip_block(data.encode(), b"\n").decode() == text


def test_aider_and_cursor_cases(tmp_path):
    repo, _ = _repo(tmp_path)
    (repo / ".aider.conf.yml").write_text("model: x\n")
    got = _agents(repo)
    assert got[".aider.conf.yml"] == ("kept", "add `read: [AGENTS.md]` by hand")
    assert (repo / ".aider.conf.yml").read_text() == "model: x\n"
    assert CURSOR_ENV not in got and not (repo / ".cursor").exists()
    (repo / ".aider.conf.yml").write_text("read: [AGENTS.md]\n")
    (repo / ".cursor").mkdir()
    got = _agents(repo)
    assert ".aider.conf.yml" not in got
    assert got[CURSOR_ENV] == ("wrote", "")
    env = json.loads((repo / CURSOR_ENV).read_text())
    from rco import __version__
    assert env == {"install": f"pip install repo-context-optimizer=={__version__} && rco map --preload"}
    got = _agents(repo)
    assert got[CURSOR_ENV] == ("kept", f"exists; install line: {cursor_install_line()}")


def test_over_cap_warns(tmp_path):
    repo, _ = _repo(tmp_path)
    (repo / "AGENTS.md").write_text("x" * 20_000 + "\n")
    action, detail = _agents(repo)["AGENTS.md"]
    n = (repo / "AGENTS.md").stat().st_size
    assert action == "added"
    assert detail == f"warning: {n} bytes; devin injects the first 16 KiB, codex caps at 32 KiB"
    assert (repo / "AGENTS.md").read_text().startswith(AGENT_BEGIN)


def test_no_agents_flag_no_agent_steps(tmp_path):
    repo, _ = _repo(tmp_path)
    assert {s.path for s in init(repo).steps} == {"rco.toml", WORKFLOW}
    assert not (repo / "AGENTS.md").exists()


# ---- rco init --agents: links, BOM, encoding, mode (card 1316, Validator letter 7061) ----

def _link(repo, name, target):
    try:
        (repo / name).symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available")


@pytest.mark.parametrize("link,real", [("CLAUDE.md", "AGENTS.md"), ("AGENTS.md", "CLAUDE.md")])
def test_agents_keeps_a_symlink_and_edits_its_target(tmp_path, link, real):
    repo, _ = _repo(tmp_path)
    (repo / real).write_text("# rules\n")
    _link(repo, link, real)
    got = _agents(repo)
    assert (repo / link).is_symlink() and os.readlink(repo / link) == real
    assert not (repo / real).is_symlink()
    data = (repo / real).read_text()
    assert data.count(AGENT_BEGIN) == 1 and data.endswith("# rules\n")
    assert (repo / link).read_text() == data
    names = ("AGENTS.md", "CLAUDE.md")
    done = [n for n in names if got[n][0] == "added"]
    assert len(done) == 1 and got[next(n for n in names if n not in done)][0] == "kept"
    again = _agents(repo)
    assert (repo / real).read_text() == data and (repo / link).is_symlink()
    assert again[done[0]] == ("kept", "current")


def test_agents_dangling_link_is_created_through(tmp_path):
    repo, _ = _repo(tmp_path)
    _link(repo, "CLAUDE.md", "AGENTS.md")
    got = _agents(repo)
    assert got["AGENTS.md"] == ("wrote", "")
    assert got["CLAUDE.md"] == ("kept", "same file as AGENTS.md")
    assert (repo / "CLAUDE.md").is_symlink()
    assert (repo / "AGENTS.md").read_text() == agent_block(AGENT_BLOCK)


@pytest.mark.parametrize("nl", ["\n", "\r\n"])
def test_agents_bom_stays_first(tmp_path, nl):
    repo, _ = _repo(tmp_path)
    text = f"# rules{nl}"
    (repo / "AGENTS.md").write_bytes(b"\xef\xbb\xbf" + text.encode())
    assert _agents(repo)["AGENTS.md"] == ("added", "")
    data = (repo / "AGENTS.md").read_bytes()
    assert data.startswith(b"\xef\xbb\xbf" + AGENT_BEGIN.encode())
    assert data.count(b"\xef\xbb\xbf") == 1
    assert _strip_block(data[3:], nl.encode()) == text.encode()
    assert _agents(repo)["AGENTS.md"] == ("kept", "current")
    assert (repo / "AGENTS.md").read_bytes() == data


def test_agents_bom_with_frontmatter(tmp_path):
    repo, _ = _repo(tmp_path)
    (repo / "AGENTS.md").write_bytes(b"\xef\xbb\xbf---\ntitle: x\n---\nbody\n")
    _agents(repo)
    data = (repo / "AGENTS.md").read_bytes()
    assert data.startswith(b"\xef\xbb\xbf---\ntitle: x\n---\n" + AGENT_BEGIN.encode())


def test_agents_non_utf8_file_is_left_alone_with_a_message(tmp_path):
    repo, _ = _repo(tmp_path)
    raw = "caf\xe9 rules\n".encode("latin-1")
    (repo / "AGENTS.md").write_bytes(raw)
    (repo / "GEMINI.md").write_text("# g\n")
    got = _agents(repo)
    assert got["AGENTS.md"] == ("kept", "not UTF-8; convert it to UTF-8 or add the block by hand")
    assert (repo / "AGENTS.md").read_bytes() == raw
    assert got["GEMINI.md"] == ("added", "")
    assert cli.main(["init", "--repo", str(repo), "--no-config", "--no-ci", "--agents"]) == Exit.OK


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_agents_keeps_the_file_mode(tmp_path):
    repo, _ = _repo(tmp_path)
    (repo / "AGENTS.md").write_text("# rules\n")
    (repo / "GEMINI.md").write_text("# g\n")
    os.chmod(repo / "AGENTS.md", 0o600)
    os.chmod(repo / "GEMINI.md", 0o640)
    _agents(repo)
    assert (repo / "AGENTS.md").stat().st_mode & 0o777 == 0o600
    assert (repo / "GEMINI.md").stat().st_mode & 0o777 == 0o640


# card 1401: everything init writes names only the current commands.
_GONE_WORDS = ("pack", "affected", "drift", "pins", "notice", "metrics measure")


def test_every_rco_command_init_writes_is_a_registered_command(tmp_path, capsys):
    real = set(cli.ROUTES)
    for flags in ([], ["--metrics"], ["--agents"], ["--hooks"], ["--metrics", "--agents", "--hooks"]):
        repo, _ = fixture.make_repo(tmp_path / f"r{len(flags)}{''.join(flags)}",
                                    {"pkg/a.py": "def f():\n    pass\n"})
        assert cli.main(["init", "--repo", str(repo), *flags]) == Exit.OK
        capsys.readouterr()
        written = [p for p in (repo / "rco.toml", repo / WORKFLOW, repo / AGENTS_FILE,
                               repo / ".githooks" / "post-merge",
                               repo / ".git" / "hooks" / "post-merge") if p.is_file()]
        assert repo / WORKFLOW in written, flags
        for p in written:
            text = p.read_text(encoding="utf-8")
            used = set(re.findall(r"\brco ([a-z][a-z-]*)", text))
            unknown = used - real - {"settings", "store"}  # prose: "rco settings", "rco store"
            assert not unknown, (flags, p.name, sorted(unknown))
            for word in _GONE_WORDS:
                assert not re.search(rf"\b{word}\b", text), (flags, p.name, word)


def test_init_source_names_no_old_command():
    from rco.init import _OLD_HOOK_RUN  # the old hook line init rewrites, kept on purpose
    init_dir = Path(__file__).resolve().parents[1] / "src" / "rco" / "init"
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(init_dir.glob("*.py")))
    text = text.replace(_OLD_HOOK_RUN, "")
    for word in ("rco pack", "rco affected", "rco drift", "pins/", "notice", "metrics measure",
                 "rco update", "rco live"):
        assert word not in text, word


def _check_run_step(text):
    yaml = _yaml_module()
    steps = yaml.safe_load(text)["jobs"]["rco"]["steps"]
    return next(s for s in steps if s.get("name") == "Report check run")


def test_report_reaches_a_check_run_a_bot_can_read():
    """Card 1278: the job summary is not readable through the API, so the report also goes to
    a check run named "rco-report" (checks: write, neutral, not for a fork's read-only token)."""
    yaml = _yaml_module()
    text = workflow_text("main")
    data = yaml.safe_load(text)
    assert data["permissions"] == {"contents": "read", "pull-requests": "read", "checks": "write"}
    report = next(s for s in data["jobs"]["rco"]["steps"] if s.get("name") == "Contract report")
    # one file feeds both surfaces, and the summary is written even when the step exits early
    assert 'report="$RUNNER_TEMP/rco-report.md"' in report["run"]
    assert "trap 'cat \"$report\" >> \"$GITHUB_STEP_SUMMARY\"' EXIT" in report["run"]
    assert 'GITHUB_STEP_SUMMARY" ||' not in report["run"] and '>> "$report" || code=$?' in report["run"]
    step = _check_run_step(text)
    assert step["continue-on-error"] is True
    assert "head.repo.full_name == github.repository" in step["if"] and "pull_request" in step["if"]
    assert 'gh api "repos/$GITHUB_REPOSITORY/check-runs" --input -' in step["run"]
    assert step["env"]["PR_HEAD"] == "${{ github.event.pull_request.head.sha }}"


def test_check_run_payload_is_the_report_cut_to_the_summary_limit(tmp_path):
    """The step's own python builds the API body: name, sha, neutral, the report as the summary."""
    run = _check_run_step(workflow_text("main"))["run"]
    code = run.split("<<'PY'", 1)[1].split("\nPY", 1)[0].split("\n", 1)[1]
    report = tmp_path / "report.md"
    for body, cut in (("# rco diff\n\nbody\n", False), ("x" * 70000, True)):
        report.write_text(body, encoding="utf-8")
        out = subprocess.run([sys.executable, "-c", code, str(report)], capture_output=True, text=True,
                             env={**os.environ, "PR_HEAD": "abc123"}, check=True).stdout
        obj = json.loads(out)
        assert (obj["name"], obj["head_sha"], obj["status"], obj["conclusion"]) == (
            "rco-report", "abc123", "completed", "neutral")
        summary = obj["output"]["summary"]
        assert (summary == body) is not cut and len(summary) < 65535
        assert summary.endswith("(report cut at 60000 characters)") is cut


# ---- rco init --agents writes the MCP client config (card 1610) ----------------

def test_agents_writes_mcp_config_once(tmp_path):
    from rco.init import MCP_CONFIG, mcp_config_text
    repo, _ = _repo(tmp_path)
    got = _agents(repo)
    assert got[MCP_CONFIG] == ("wrote", "")
    assert (repo / MCP_CONFIG).read_text() == mcp_config_text()
    assert json.loads(mcp_config_text()) == {
        "mcpServers": {"rco": {"command": "rco", "args": ["mcp"]}}}
    assert ".cursor/mcp.json" not in got and not (repo / ".cursor").exists()
    again = _agents(repo)
    assert again[MCP_CONFIG] == ("kept", "exists; not overwritten")


def test_agents_keeps_existing_mcp_config(tmp_path):
    from rco.init import MCP_CONFIG
    repo, _ = _repo(tmp_path)
    (repo / MCP_CONFIG).write_text('{"mcpServers": {"other": {}}}\n')
    assert _agents(repo)[MCP_CONFIG] == ("kept", "exists; not overwritten")
    assert (repo / MCP_CONFIG).read_text() == '{"mcpServers": {"other": {}}}\n'


def test_agents_writes_cursor_mcp_config_when_cursor_dir_exists(tmp_path):
    from rco.init import CURSOR_MCP, mcp_config_text
    repo, _ = _repo(tmp_path)
    (repo / ".cursor").mkdir()
    got = _agents(repo)
    assert got[CURSOR_MCP] == ("wrote", "")
    assert (repo / CURSOR_MCP).read_text() == mcp_config_text()


def test_agents_block_names_touch():
    assert "`rco touch SYMBOL...`" in AGENT_BLOCK


def test_init_without_agents_writes_no_mcp_config(tmp_path):
    repo, _ = _repo(tmp_path)
    init(repo)
    assert not (repo / ".mcp.json").exists()
