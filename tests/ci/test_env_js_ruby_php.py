"""Regressions for the JavaScript, Ruby and PHP environment gaps (card 1422).

Each case names the false skip or the always-run it came from, records a green
tree, moves one thing, and asserts what `rco tests --passed` does. Probes are
faked except where a test says it runs the real tool. The same repros ran
against the real tools (npm, pnpm, bun, Bundler, php) in
/workspace/bui69/evidence/ on the box; tests/ci/test_env_matrix.py covers each
default variable and the installed-set case once per language.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
from pathlib import Path

import pytest

from rco.ci import env, passed
from rco.ci.affected import affected
from rco.registry import pick
from tests.ci.test_passed import git, write

JS = {"package.json": json.dumps({"dependencies": {"leftish": "^1.0.0"}}), "index.js": "x\n",
      "index.test.js": "x\n"}
RUBY = {"Gemfile": "source 'https://rubygems.org'\n", "lib/a.rb": "X = 1\n", "spec/a_spec.rb": "x\n"}
PHP = {"composer.json": "{}\n", "src/A.php": "<?php\n", "tests/ATest.php": "<?php\n"}
VARS = ("NODE_OPTIONS", "NODE_ENV", "NODE_PATH", "RUBYOPT", "RUBYLIB", "GEM_HOME", "GEM_PATH", "BUNDLE_WITHOUT",
        "BUNDLE_WITH", "BUNDLE_PATH", "BUNDLE_GEMFILE", "PHP_INI_SCAN_DIR", "PHPRC", "XDEBUG_MODE", "XDEBUG_CONFIG",
        "RCO_TESTS_LEG", "BUNDLE_USER_CONFIG", "BUNDLE_USER_HOME", "BUNDLE_APP_CONFIG")


@pytest.fixture
def world(monkeypatch, tmp_path):
    """Fake tools by command line (else by program name); this host is not in a container."""
    for name in VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.setattr(env, "container", lambda: env.NONE)
    out: dict[str, bytes | None] = {"node": b"v22.11.0\n", "ruby": b"ruby 3.3.1\n", "php": b"PHP 8.4.1\n",
                                    "gem": b"rake (13.0.6)\n", "bundle": b"  * rake (13.0.6)\n",
                                    "bun": b"1.1.0\n", "composer": b"{}\n"}
    monkeypatch.setattr(env, "_run", lambda argv, cwd: out.get(" ".join(argv), out.get(argv[0])))
    return out


def repo_with(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    c0 = write(repo, {"README.md": "x\n"}, "base")
    return repo, c0, write(repo, files, "add the code and its test")


def recorded(repo: Path, c1: str) -> tuple[env.Env, str]:
    e = env.detect(repo, c1)
    assert e.digest is not None, e.undetected
    return e, passed.record(repo, c1, e).name()


def skips(repo: Path, c0: str, c1: str, rec: str) -> bool:
    return affected(repo, c0, c1, passed=[rec]).passed.mode == "skip"


def test_control_nothing_changed_skips(tmp_path, world):
    for name, files in (("js", JS), ("ruby", RUBY), ("php", PHP)):
        repo, c0, c1 = repo_with(tmp_path / name, files)
        assert skips(repo, c0, c1, recorded(repo, c1)[1])


@pytest.mark.parametrize("var", ["NODE_OPTIONS", "NODE_ENV", "NODE_PATH"])
def test_j2_node_variables_that_change_results_do_not_skip(tmp_path, world, monkeypatch, var):
    repo, c0, c1 = repo_with(tmp_path, JS)
    _, rec = recorded(repo, c1)
    monkeypatch.setenv(var, "production")
    assert not skips(repo, c0, c1, rec)


def test_j6_missing_node_modules_is_a_state_not_envnone(tmp_path, world):
    """npm ls exits 1 for a declared dependency that is not installed; the digest used to be undetected."""
    repo, c0, c1 = repo_with(tmp_path, JS)
    e, rec = recorded(repo, c1)
    assert "lock:js" in [c.name for c in e.components] and passed.record(repo, c1, e).env != env.NONE
    assert skips(repo, c0, c1, rec)  # the same missing state: skips
    pkg = repo / "node_modules/leftish/package.json"
    pkg.parent.mkdir(parents=True)
    pkg.write_text('{"name": "leftish", "version": "1.0.0"}')  # installed since the record
    assert not skips(repo, c0, c1, rec)


def test_j8_out_of_range_dependency_is_a_state_not_envnone(tmp_path, world):
    repo, c0, c1 = repo_with(tmp_path, JS)
    pkg = repo / "node_modules/leftish/package.json"
    pkg.parent.mkdir(parents=True)
    pkg.write_text('{"name": "leftish", "version": "2.0.0"}')  # outside ^1.0.0
    _, rec = recorded(repo, c1)
    assert skips(repo, c0, c1, rec)
    pkg.write_text('{"name": "leftish", "version": "2.1.0"}')
    assert not skips(repo, c0, c1, rec)


def test_j11_a_workspace_packages_own_node_modules_is_in_the_set(tmp_path, world):
    repo, c0, c1 = repo_with(tmp_path, {**JS, "packages/a/package.json": "{}\n"})
    pkg = repo / "packages/a/node_modules/inner/package.json"
    pkg.parent.mkdir(parents=True)
    pkg.write_text('{"name": "inner", "version": "1.0.0"}')
    _, rec = recorded(repo, c1)
    pkg.write_text('{"name": "inner", "version": "1.1.0"}')
    assert not skips(repo, c0, c1, rec)


@pytest.mark.parametrize("lock", ["package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock",
                                  "bun.lock", "bun.lockb", "deno.lock"])
def test_a_root_lock_of_any_package_manager_keys_the_tree_and_the_set_is_not_read(tmp_path, world, lock):
    repo, c0, c1 = repo_with(tmp_path, {**JS, lock: "v1\n"})
    e, rec = recorded(repo, c1)
    pkg = repo / "node_modules/leftish/package.json"
    pkg.parent.mkdir(parents=True)
    pkg.write_text('{"name": "leftish", "version": "1.4.0"}')  # drift from the lock: the tree is the key
    assert env.detect(repo, c1).digest == e.digest and skips(repo, c0, c1, rec)
    c2 = write(repo, {lock: "v2\n"}, "lock bump")
    assert not skips(repo, c1, c2, rec)


def test_a_lock_only_in_a_fixture_is_not_the_root_lock(tmp_path, world):
    repo, c0, c1 = repo_with(tmp_path, {**JS, "test/fixtures/app/yarn.lock": "v1\n"})
    _, rec = recorded(repo, c1)
    pkg = repo / "node_modules/leftish/package.json"
    pkg.parent.mkdir(parents=True)
    pkg.write_text('{"name": "leftish", "version": "1.4.0"}')
    assert not skips(repo, c0, c1, rec)


def test_bun_version_is_keyed_when_the_tree_has_bun_files_and_not_otherwise(tmp_path, world):
    repo, c0, c1 = repo_with(tmp_path / "bun", {**JS, "bun.lock": "{}\n"})
    _, rec = recorded(repo, c1)
    world["bun"] = b"1.2.0\n"
    assert not skips(repo, c0, c1, rec)
    node, n0, n1 = repo_with(tmp_path / "node", JS)
    _, nrec = recorded(node, n1)
    world["bun"] = b"1.3.0\n"  # a node tree never reads it
    assert skips(node, n0, n1, nrec)


def test_deno_version_is_keyed_and_a_missing_one_is_a_value(tmp_path, world):
    repo, c0, c1 = repo_with(tmp_path, {**JS, "deno.json": "{}\n"})
    world["deno"] = None  # not on PATH: the tests may run under node
    _, rec = recorded(repo, c1)
    world["deno"] = b"deno 2.0.0\n"
    assert not skips(repo, c0, c1, rec)


@pytest.mark.parametrize("var", ["RUBYOPT", "BUNDLE_WITHOUT", "BUNDLE_PATH", "RUBYLIB"])
def test_b1_b3_ruby_variables_that_change_results_do_not_skip(tmp_path, world, monkeypatch, var):
    repo, c0, c1 = repo_with(tmp_path, {**RUBY, "Gemfile.lock": "GEM\n"})
    _, rec = recorded(repo, c1)
    monkeypatch.setenv(var, "x")
    assert not skips(repo, c0, c1, rec)


def test_b4_gems_vendored_by_bundler_are_in_the_set(tmp_path, world):
    """No Gemfile.lock in the tree; Bundler installed into vendor/bundle, which `gem list` never shows."""
    repo, c0, c1 = repo_with(tmp_path, RUBY)
    _, rec = recorded(repo, c1)
    assert skips(repo, c0, c1, rec)
    world["bundle"] = b"  * rake (13.2.1)\n"  # the vendored gem moved; `gem list` did not
    assert not skips(repo, c0, c1, rec)


def test_b4_a_bundle_that_cannot_list_runs_the_tests(tmp_path, world):
    repo, c0, c1 = repo_with(tmp_path, RUBY)
    world["bundle"] = None
    assert env.detect(repo, c1).digest is None and "lock:ruby" in env.detect(repo, c1).undetected


def test_b5_bundlers_untracked_local_config_is_keyed(tmp_path, world):
    repo, c0, c1 = repo_with(tmp_path, {**RUBY, "Gemfile.lock": "GEM\n"})
    _, rec = recorded(repo, c1)
    (repo / ".bundle").mkdir()
    (repo / ".bundle/config").write_text('---\nBUNDLE_WITHOUT: "test"\n')
    assert not skips(repo, c0, c1, rec)


@pytest.mark.parametrize("var", ["PHP_INI_SCAN_DIR", "PHPRC", "XDEBUG_MODE", "XDEBUG_CONFIG"])
def test_h2_h3_php_variables_that_change_results_do_not_skip(tmp_path, world, monkeypatch, var):
    repo, c0, c1 = repo_with(tmp_path, {**PHP, "composer.lock": "{}\n"})
    _, rec = recorded(repo, c1)
    monkeypatch.setenv(var, "coverage")
    assert not skips(repo, c0, c1, rec)


def test_h2_the_effective_ini_settings_are_a_default_component():
    ini = [c for c in pick("php").test_env.runtime if c.startswith("cmd:php -r")]
    assert len(ini) == 1 and "ini_get_all" in ini[0] and shlex.split(ini[0].removeprefix("cmd:"))[:2] == ["php", "-r"]


def test_h2_a_changed_ini_setting_does_not_skip(tmp_path, world):
    repo, c0, c1 = repo_with(tmp_path, {**PHP, "composer.lock": "{}\n"})
    ini = next(c.removeprefix("cmd:") for c in pick("php").test_env.runtime if "ini_get_all" in c)
    world[" ".join(shlex.split(ini))] = b"array ('zend.assertions' => '1')"
    _, rec = recorded(repo, c1)
    world[" ".join(shlex.split(ini))] = b"array ('zend.assertions' => '-1')"
    assert not skips(repo, c0, c1, rec)


@pytest.mark.skipif(shutil.which("php") is None, reason="needs the php command")
def test_h2_real_php_reports_an_ini_file_added_through_the_scan_directory(tmp_path, monkeypatch):
    """Run the real tool: the same scan directory, one file's content changed, no variable moved."""
    ini = next(c for c in pick("php").test_env.runtime if "ini_get_all" in c)
    scan = tmp_path / "ini.d"
    scan.mkdir()
    monkeypatch.setenv("PHP_INI_SCAN_DIR", os.pathsep + str(scan))  # PHP splits it on ; on Windows
    monkeypatch.delenv("PHPRC", raising=False)
    (scan / "a.ini").write_text("zend.assertions=1\n")
    before = env.probe(ini, tmp_path, [])
    assert before is not None and env.probe(ini, tmp_path, []) == before  # stable
    (scan / "a.ini").write_text("zend.assertions=-1\n")
    assert env.probe(ini, tmp_path, []) != before
