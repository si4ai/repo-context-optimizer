"""The shared scanner (rco.lang.engine): never raises, deterministic."""
import random

import pytest

from rco.lang.go.extract import GoExtractor
from rco.lang.js.extract import JsExtractor
from rco.lang.rust.extract import RustExtractor
from rco.lang.sh.extract import ShellExtractor
from rco.core.model import SourceFile


@pytest.mark.parametrize("ex,path", [(JsExtractor(), "x.ts"), (JsExtractor(), "x.js"),
                                     (GoExtractor(), "x.go"), (RustExtractor(), "x.rs"),
                                     (ShellExtractor(), "x.sh"), (ShellExtractor(), "x.ps1")])
def test_scanner_never_raises_and_is_deterministic(ex, path):
    rng = random.Random(1234)
    alphabet = "{}()[]<>;:,.=/*'\"`#\\\n abcfnpu_$r!?"
    for _ in range(200):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 120)))
        a = ex.extract(SourceFile(path, "0", text.encode()))
        b = ex.extract(SourceFile(path, "0", text.encode()))
        assert a == b and len(a) == 1
