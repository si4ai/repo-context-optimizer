"""What a Ruby run depends on besides the git tree (card 1422).

`runtime` is the `probe:ruby` component: Bundler's settings files, which the
install step writes and git rarely keeps (`bundle config set --local path
vendor/bundle` writes .bundle/config; `without` does too). `installed` is the
resolved set when no Gemfile.lock is committed: the gems on the system and, for
a tree with a Gemfile, the gems of its bundle, which Bundler resolves from
vendor/bundle, BUNDLE_PATH or the system. A gem Bundler loads from a directory
outside the tree (a `path:` gem, a `bundle config local.NAME` checkout) is
listed by version only, and its files change under one version, so each such
directory is hashed by its files' path, size and modification time (card 1442).
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Sequence

from rco.core import textio
from rco.lang.common import files_signature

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
            text = textio.decode_outside(textio.read_outside(f))
        except OSError:
            text = "absent"
        parts.append(text.replace(str(top), "<top>"))
    return textio.key_bytes("\n\0".join(parts))


def installed(top: Path, run: Run, paths: Sequence[str] = ()) -> bytes | None:
    """`gem list`, plus `bundle list` for a tree with a Gemfile; not detected when
    either fails (a bundle with a missing gem, or no Bundler)."""
    gems = run(["gem", "list"])
    if gems is None:
        return None
    if not any((top / g).is_file() for g in GEMFILES):
        return gems
    bundled = run(["bundle", "list"])
    if bundled is None:
        return None
    out = gems + b"\1" + bundled
    outside = _outside_gems(top, run(["bundle", "list", "--paths"]))
    return None if outside is None else out + b"\1" + outside


def _outside_gems(top: Path, listed: bytes | None) -> bytes | None:
    """The files of each bundled gem directory that is neither in the tree nor an installed
    or git-cloned gem (those sit in a `gems` directory, named for their version or revision);
    empty when there is none, None when one has too many files to read."""
    if listed is None:
        return b""
    real = os.path.realpath(top)
    out = []
    for line in textio.decode_outside(listed.partition(b'\x00')[0]).splitlines():
        path = line.strip()
        if not os.path.isabs(path) or not os.path.isdir(path):
            continue
        path = os.path.realpath(path)
        if path == real or path.startswith(real + os.sep) or os.path.basename(os.path.dirname(path)) == "gems":
            continue
        sig = files_signature(path)
        if sig is None:
            return None
        out.append(f"{path}\n{sig}")
    return textio.key_bytes("\n".join(sorted(out)))
