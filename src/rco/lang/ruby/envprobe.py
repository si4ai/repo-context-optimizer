"""What a Ruby run depends on besides the git tree (card 1422).

`runtime` is the `probe:ruby` component: Bundler's settings files, which the
install step writes and git rarely keeps (`bundle config set --local path
vendor/bundle` writes .bundle/config; `without` does too). `installed` is the
resolved set when no Gemfile.lock is committed: the gems on the system and, for
a tree with a Gemfile, the gems of its bundle, which Bundler resolves from
vendor/bundle, BUNDLE_PATH or the system.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Sequence

Run = Callable[[list[str]], "bytes | None"]

GEMFILES = ("Gemfile", "gems.rb")


def _settings_files(top: Path) -> list[Path]:
    """Bundler's local, app and user settings files, in its order of priority."""
    env = os.environ
    user = env.get("BUNDLE_USER_CONFIG") or Path(env.get("BUNDLE_USER_HOME") or Path.home() / ".bundle") / "config"
    app = Path(env.get("BUNDLE_APP_CONFIG") or top / ".bundle") / "config"
    return [Path(app), Path(user)]


def runtime(top: Path, run: Run) -> bytes:
    """The text of each Bundler settings file, `absent` for one that is not there."""
    parts = []
    for f in _settings_files(top):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = "absent"
        parts.append(text.replace(str(top), "<top>"))
    return "\n\0".join(parts).encode()


def installed(top: Path, run: Run, paths: Sequence[str] = ()) -> bytes | None:
    """`gem list`, plus `bundle list` for a tree with a Gemfile; not detected when
    either fails (a bundle with a missing gem, or no Bundler)."""
    gems = run(["gem", "list"])
    if gems is None:
        return None
    if not any((top / g).is_file() for g in GEMFILES):
        return gems
    bundled = run(["bundle", "list"])
    return None if bundled is None else gems + b"\1" + bundled
