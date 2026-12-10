"""The native toolchain a C or C++ build uses beyond `cc` and `c++` (card 1442).

`probe` is the `probe:c` component: the `gcc`, `clang` and `pkg-config`
versions (a tool that is not installed reads as `absent`, a value: the run
stays detected), the system libraries `pkg-config` lists with their versions,
and on macOS the Xcode SDK (rco.lang.xcode). A build that links `-lssl` or a
`find_package` finds the library through the system, not the tree, so an
`apt install` or an upgrade that moves it must not skip the tests.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Sequence

from rco.core import textio
from rco.lang import xcode

Run = Callable[[Sequence[str]], "bytes | None"]

COMPILERS = ("gcc", "clang")


def _libraries(run: Run) -> bytes:
    """Each library `pkg-config --list-all` names, with its version; the list alone when a
    version cannot be read, `absent` when pkg-config is not installed."""
    listed = run(["pkg-config", "--list-all"])
    if listed is None:
        return b"absent"
    names = [line.split(None, 1)[0] for line in listed.partition(b"\0")[0].splitlines() if line.strip()]
    versions = run(["pkg-config", "--modversion", *[textio.decode_outside(n) for n in names]]) if names else b""
    return listed + b"\1" + (b"no versions" if versions is None else versions)


def probe(top: Path, run: Run) -> bytes:
    out = []
    for tool in (*COMPILERS, "pkg-config"):
        got = run([tool, "--version"])
        out.append(textio.key_bytes(f"{tool} --version\n") + (b"absent" if got is None else got))
    out.append(b"pkg-config libraries\n" + _libraries(run))
    out.append(b"xcode\n" + xcode.sdk(run))
    return b"\1".join(out)
