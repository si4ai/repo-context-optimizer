"""The Xcode toolchain a macOS run builds against, for Swift and C (card 1442).

The Xcode and its SDK are installed outside the tree and picked by
`xcode-select` or DEVELOPER_DIR, so the same tree builds against another SDK
after an Xcode upgrade. `sdk` is the bytes of `xcodebuild -version` and
`xcrun --show-sdk-version`. A tool that is missing or fails reads as `absent`
(a command-line-tools-only machine has no `xcodebuild`): that is a value, so
the run stays detected. Off macOS it is a fixed value and runs nothing.
"""
from __future__ import annotations

import platform
from typing import Callable, Sequence

from rco.core import textio

Run = Callable[[Sequence[str]], "bytes | None"]

COMMANDS = (("xcodebuild", "-version"), ("xcrun", "--show-sdk-version"))


def sdk(run: Run) -> bytes:
    """The Xcode and SDK versions on macOS, `not macOS` elsewhere."""
    if platform.system() != "Darwin":
        return b"not macOS"
    out = []
    for argv in COMMANDS:
        got = run(list(argv))
        out.append(textio.key_bytes(" ".join(argv)) + b"\n" + (b"absent" if got is None else got))
    return b"\1".join(out)
