"""The JavaScript environment probes (card 1422): the installed set read from node_modules,
and the Bun and Deno versions."""
from __future__ import annotations

import json
import os
from pathlib import Path

from rco.lang.js import envprobe


def pkg(root: Path, rel: str, name: str, version: str) -> None:
    d = root / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "package.json").write_text(json.dumps({"name": name, "version": version}))


def never(argv):
    raise AssertionError(f"ran {argv}")


def test_no_node_modules_is_the_empty_set_not_an_error(tmp_path):
    assert envprobe.installed(tmp_path, never) == b""


def test_a_version_change_changes_the_set(tmp_path):
    pkg(tmp_path, "node_modules/a", "a", "1.0.0")
    first = envprobe.installed(tmp_path, never)
    pkg(tmp_path, "node_modules/a", "a", "1.1.0")
    assert envprobe.installed(tmp_path, never) != first


def test_a_version_outside_the_declared_range_is_still_listed(tmp_path):
    (tmp_path / "package.json").write_text('{"dependencies": {"a": "^1.0.0"}}')
    pkg(tmp_path, "node_modules/a", "a", "2.0.0")  # what `npm ls` calls invalid and exits 1 for
    assert b"a 2.0.0" in envprobe.installed(tmp_path, never)


def test_scopes_nested_and_workspace_modules_are_listed(tmp_path):
    pkg(tmp_path, "node_modules/@org/b", "@org/b", "2.0.0")
    pkg(tmp_path, "node_modules/a/node_modules/inner", "inner", "3.0.0")
    pkg(tmp_path, "packages/w/node_modules/c", "c", "4.0.0")
    out = envprobe.installed(tmp_path, never).decode()
    for line in ("@org/b 2.0.0", "inner 3.0.0", "c 4.0.0"):
        assert line in out


def test_pnpm_layout_lists_the_store_and_the_links(tmp_path):
    pkg(tmp_path, "node_modules/.pnpm/is-number@7.0.0/node_modules/is-number", "is-number", "7.0.0")
    os.symlink(".pnpm/is-number@7.0.0/node_modules/is-number", tmp_path / "node_modules/is-number")
    lines = envprobe.installed(tmp_path, never).decode().splitlines()
    assert any(line.endswith("is-number 7.0.0") and "->" not in line for line in lines)  # the store entry
    assert any("->" in line and line.endswith("is-number 7.0.0") for line in lines)  # the link


def test_the_checkout_path_does_not_change_the_set(tmp_path):
    for name in ("one", "two"):
        pkg(tmp_path / name, "node_modules/a", "a", "1.0.0")
        os.symlink(str(tmp_path / name / "node_modules/a"), tmp_path / name / "node_modules/l")
    assert envprobe.installed(tmp_path / "one", never) == envprobe.installed(tmp_path / "two", never)


def test_hidden_directories_and_bin_are_not_read(tmp_path):
    pkg(tmp_path, ".cache/x/node_modules/hidden", "hidden", "1.0.0")
    (tmp_path / "node_modules/.bin").mkdir(parents=True)
    (tmp_path / "node_modules/.bin/tool").write_text("")
    assert envprobe.installed(tmp_path, never) == b""


def test_a_corrupt_manifest_is_listed_as_unreadable(tmp_path):
    (tmp_path / "node_modules/a").mkdir(parents=True)
    (tmp_path / "node_modules/a/package.json").write_text("{not json")
    assert envprobe.installed(tmp_path, never).endswith(b"unreadable")


def test_bun_and_deno_are_read_only_for_a_tree_that_uses_them(tmp_path):
    assert envprobe.runtime(tmp_path, never) == b""
    (tmp_path / "bun.lock").write_text("{}")
    (tmp_path / "deno.json").write_text("{}")
    ran = []

    def run(argv):
        ran.append(argv)
        return b"1.2.3\0" if argv[0] == "bun" else None  # deno is not on PATH

    out = envprobe.runtime(tmp_path, run).decode()
    assert ran == [["bun", "--version"], ["deno", "--version"]]
    assert "bun=1.2.3" in out and "deno=absent" in out
