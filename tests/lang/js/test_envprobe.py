"""The JavaScript environment probes (card 1422): the installed set read from node_modules,
and the Bun and Deno versions."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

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
    # what pnpm writes: a relative target in the OS's own separator. On Windows a link made without
    # target_is_directory is a file link, and a "/" in a relative target is not followed.
    os.symlink(os.path.join(".pnpm", "is-number@7.0.0", "node_modules", "is-number"),
               tmp_path / "node_modules/is-number", target_is_directory=True)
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
    node = lambda argv: b"v24.1.0\0" if argv[0] == "node" else None
    assert envprobe.runtime(tmp_path, node) == b"node=v24.1.0\0"
    (tmp_path / "bun.lock").write_text("{}")
    (tmp_path / "deno.json").write_text("{}")
    ran = []

    def run(argv):
        ran.append(argv)
        return {"node": b"v24.1.0\0", "bun": b"1.2.3\0"}.get(argv[0])  # deno is not on PATH

    out = envprobe.runtime(tmp_path, run).decode()
    assert ran == [["node", "--version"], ["bun", "--version"], ["deno", "--version"]]
    assert "node=v24.1.0" in out and "bun=1.2.3" in out and "deno=absent" in out


@pytest.mark.parametrize("tool,files", [("bun", ("bun.lock",)), ("bun", ("bunfig.toml",)),
                                        ("deno", ("deno.json", "deno.lock"))])
def test_a_bun_or_deno_only_runner_without_node_stays_detected(tmp_path, tool, files):
    """Card 1440: no node on PATH, the tree's runner is: a value, not envnone."""
    for f in files:
        (tmp_path / f).write_text("{}")
    v1 = lambda argv: b"1.1.0\0" if argv[0] == tool else None
    v2 = lambda argv: b"1.2.0\0" if argv[0] == tool else None
    one = envprobe.runtime(tmp_path, v1)
    assert one is not None and b"node=absent" in one
    assert envprobe.runtime(tmp_path, v2) not in (None, one)  # its version still moves the digest


def test_no_node_and_no_runner_the_tree_uses_is_not_detected(tmp_path):
    missing = lambda argv: None
    assert envprobe.runtime(tmp_path, missing) is None
    (tmp_path / "bun.lock").write_text("{}")
    assert envprobe.runtime(tmp_path, missing) is None  # bun.lock but no bun either


def test_yarn_pnp_map_keys_the_set_without_node_modules(tmp_path):
    """Card 1440: Plug'n'Play has no node_modules; .pnp.cjs moves when a package does."""
    empty = envprobe.installed(tmp_path, never)
    (tmp_path / ".pnp.cjs").write_text('["is-number", "npm:7.0.0"]\n')
    one = envprobe.installed(tmp_path, never)
    assert one != empty
    (tmp_path / ".pnp.cjs").write_text('["is-number", "npm:6.0.0"]\n')
    assert envprobe.installed(tmp_path, never) not in (empty, one)


def test_pnp_map_reads_the_same_in_any_checkout(tmp_path):
    outs = []
    for name in ("one", "two"):
        top = tmp_path / name
        top.mkdir()
        (top / ".pnp.cjs").write_text(f'"{top}/.yarn/unplugged/x"\n')
        outs.append(envprobe.installed(top, never))
    assert outs[0] == outs[1]


def test_a_package_linked_from_outside_the_tree_is_read_by_its_files(tmp_path):
    """Card 1440: `npm link` shows the link and its package.json version; an edit
    to the linked code at the same version still changes the set."""
    top, lib = tmp_path / "app", tmp_path / "lib"
    pkg(tmp_path, "lib", "lib", "1.0.0")
    (lib / "index.js").write_text("module.exports = 1\n")
    (top / "node_modules").mkdir(parents=True)
    os.symlink(lib, top / "node_modules/lib")
    before = envprobe.installed(top, never)
    (lib / "index.js").write_text("module.exports = 22\n")
    assert envprobe.installed(top, never) != before


def test_a_link_inside_the_tree_is_keyed_by_the_tree(tmp_path):
    pkg(tmp_path, "packages/w", "w", "1.0.0")
    (tmp_path / "node_modules").mkdir()
    os.symlink(tmp_path / "packages/w", tmp_path / "node_modules/w")
    before = envprobe.installed(tmp_path, never)
    assert b"linked" not in before
    (tmp_path / "packages/w/index.js").write_text("x\n")  # a tree change, not an env change
    assert envprobe.installed(tmp_path, never) == before
