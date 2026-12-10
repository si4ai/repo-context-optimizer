"""What Swift tests depend on beyond the tree (card 1422).

resolved (TestEnv.installed_probe): with no Package.resolved in the tree, `swift package resolve`
resolves the package's dependencies as `swift test` will (an untracked
Package.resolved in the working tree pins them, as it pins the tests' build)
and writes Package.resolved at the package root; its pins (identity,
location, revision, version or branch) are hashed. With no Package.resolved
after the resolve, the package has no pinned dependency only when
`swift package show-dependencies --format json` lists none; otherwise it
is not detected, as it is without Package.swift at the root (an Xcode
project, CocoaPods) or without swift.

probe: the `probe:swift` component, the Xcode and SDK versions on macOS
(rco.lang.xcode); the SDK is installed outside the tree (card 1442).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Sequence

from rco.core import textio
from rco.lang import xcode

Run = Callable[[Sequence[str]], "bytes | None"]


def probe(top: Path, run: Run) -> bytes:
    """The Xcode toolchain this run builds against."""
    return xcode.sdk(run)


def _pins(data: dict) -> list | None:
    pins = data.get("pins", (data.get("object") or {}).get("pins"))  # version 2 and 3; version 1
    return pins if isinstance(pins, list) else None


def resolved(top: Path, run: Run, paths: Sequence[str]) -> bytes | None:
    """The package's pinned dependencies, or None (not detected)."""
    if "Package.swift" not in paths or run(["swift", "package", "resolve"]) is None:
        return None
    try:
        text = (top / "Package.resolved").read_bytes()
    except FileNotFoundError:
        shown = run(["swift", "package", "show-dependencies", "--format", "json"])
        try:
            deps = json.loads(shown.partition(b"\0")[0]).get("dependencies") if shown else None
        except ValueError:
            return None
        return b"pins: none" if deps == [] else None
    except OSError:
        return None
    try:
        pins = _pins(json.loads(text))
    except ValueError:
        return None
    if pins is None:
        return None
    key = lambda p: str(p.get("identity") or p.get("package") or "")  # noqa: E731
    return textio.key_bytes(json.dumps(sorted(pins, key=key), sort_keys=True))
