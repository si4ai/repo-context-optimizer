"""Card 1343: map tokens are o200k, or characters / 3.5; card 1388: counted from the JSON."""
import math
from pathlib import Path

import pytest

tiktoken = pytest.importorskip("tiktoken")

from rco.core import gitread
from rco.core.forest_model import estimate_tokens
from rco.core.pack import map_json, pack

REPO = Path(__file__).resolve().parents[3]
FORS = (
    "src/rco/core/pack/run.py",
    "src/rco/cli.py",
    "src/rco/measure/baseline.py",
    "src/rco/core/imports.py",
    "src/rco/core/build.py",
)


def _o200k(text: str) -> int:
    return len(tiktoken.get_encoding("o200k_base").encode(text, disallowed_special=()))


def test_tiktoken_o200k_is_available():
    assert _o200k("abcde") >= 1


def test_used_is_o200k_of_the_emitted_json():
    # card 1388: used counts the JSON `rco map` emits, for 5 --for files on this repo
    sha = gitread.resolve(REPO, "HEAD")
    for path in FORS:
        assert (REPO / path).is_file(), path
        p = pack(REPO, sha, [path])
        assert p.used == _o200k(map_json(p).decode()), path


def test_estimate_tokens_matches_o200k_when_installed():
    text = "# rco pack\nmodule rco.pack\n  def pack(repo, sha) -> Pack\n"
    assert estimate_tokens(text) == _o200k(text)
    assert estimate_tokens(text) > (len(text) + 3) // 4 or len(text) < 8


def test_fallback_is_characters_over_3_5(monkeypatch):
    import rco.core.forest_model as fm
    monkeypatch.setattr(fm, "_enc", None)
    monkeypatch.setattr(fm, "_enc_failed", True)
    assert fm.estimate_tokens("") == 0
    assert fm.estimate_tokens("a") == 1
    for n in (1, 3, 4, 7, 8, 35, 36, 100):
        assert fm.estimate_tokens("x" * n) == math.ceil(n / 3.5)
    # conservative: at least the old characters / 4 count
    assert fm.estimate_tokens("x" * 100) >= (100 + 3) // 4
