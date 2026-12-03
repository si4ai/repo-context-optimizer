"""Cargo's config files outside the tree feed the Rust environment (card 1433, envcheck R2)."""
from __future__ import annotations

from rco.lang.rust.env import FLAG_VARS, cargo_config

FLAGS = b'[build]\nrustflags = ["--cfg", "foo"]\n'


def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("CARGO_HOME", str(tmp_path / "home"))
    for v in FLAG_VARS:
        monkeypatch.delenv(v, raising=False)


def test_cargo_home_config_changes_the_bytes(tmp_path, monkeypatch):
    _clean(monkeypatch, tmp_path)
    top = tmp_path / "w" / "repo"
    top.mkdir(parents=True)
    none = cargo_config(top)
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "config.toml").write_bytes(FLAGS)
    assert cargo_config(top) != none


def test_a_config_above_the_checkout_and_the_old_name_count(tmp_path, monkeypatch):
    _clean(monkeypatch, tmp_path)
    top = tmp_path / "w" / "repo"
    top.mkdir(parents=True)
    none = cargo_config(top)
    (tmp_path / "w" / ".cargo").mkdir()
    (tmp_path / "w" / ".cargo" / "config").write_bytes(FLAGS)
    above = cargo_config(top)
    assert above != none
    (top / ".cargo").mkdir()
    (top / ".cargo" / "config.toml").write_bytes(FLAGS)
    assert cargo_config(top) not in (none, above)


def test_keyed_by_place_not_by_checkout_path(tmp_path, monkeypatch):
    _clean(monkeypatch, tmp_path)
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "config.toml").write_bytes(FLAGS)
    a, b = tmp_path / "one" / "repo", tmp_path / "two" / "deeper" / "repo"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    assert cargo_config(a) == cargo_config(b)


def test_set_but_empty_rustflags_counts_only_with_a_config(tmp_path, monkeypatch):
    # cargo takes RUSTFLAGS="" over build.rustflags: with a config the two differ
    _clean(monkeypatch, tmp_path)
    top = tmp_path / "repo"
    top.mkdir()
    bare = cargo_config(top)
    monkeypatch.setenv("RUSTFLAGS", "")
    assert cargo_config(top) == bare  # no config: empty and unset build the same
    monkeypatch.delenv("RUSTFLAGS")
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "config.toml").write_bytes(FLAGS)
    unset = cargo_config(top)
    monkeypatch.setenv("RUSTFLAGS", "")
    assert cargo_config(top) != unset
