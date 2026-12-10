"""Cargo's configuration outside the git tree, for the `probe:rust` component (card 1433).

Cargo merges `.cargo/config.toml` (or the older `.cargo/config`) from the
directory it runs in and every directory above it, then `$CARGO_HOME`
(default `~/.cargo`). A `[build] rustflags` or `[profile]` table there
changes what the tests build with while the tree stays the same. Each file
that exists is hashed by where it sits (the top, above it, CARGO_HOME) and
its bytes, not by its absolute path, so two checkout directories of one
tree under the same config agree.

With a config file in play, a flag variable set but empty is not unset:
cargo takes `RUSTFLAGS=""` over `build.rustflags`, so the set-but-empty
ones are listed (the `env:` component counts empty as unset).
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from rco.core import textio

CONFIG_NAMES = ("config.toml", "config")
# cargo reads these before the config's build.rustflags / build.rustdocflags
FLAG_VARS = ("CARGO_ENCODED_RUSTFLAGS", "RUSTFLAGS", "CARGO_BUILD_RUSTFLAGS",
             "CARGO_ENCODED_RUSTDOCFLAGS", "RUSTDOCFLAGS", "CARGO_BUILD_RUSTDOCFLAGS")


def cargo_config(top: Path, run: Callable[[list[str]], bytes | None] | None = None) -> bytes:
    """The bytes to hash for cargo's config files around top."""
    home = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")
    places = [("top", top / ".cargo")] + [("above", d / ".cargo") for d in top.parents] + [("home", home)]
    out: list[bytes] = []
    for where, d in places:
        for name in CONFIG_NAMES:
            try:
                data = (d / name).read_bytes()
            except OSError:
                continue
            out.append(textio.key_bytes(f"{where} {name}\n") + data)
    if out:
        empty = [v for v in FLAG_VARS if os.environ.get(v) == ""]
        out.append(textio.key_bytes("set empty: " + " ".join(empty)))
    return b"\0".join(out)
