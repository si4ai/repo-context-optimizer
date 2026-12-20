"""Cleanup of benign false positives for rco suspects (card 1498, 0.3.2)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rco.ci import suspect_rules as R  # noqa: E402
from rco.ci import suspects  # noqa: E402


def _rules(path: str, text: str) -> set[str]:
    return {h.rule for h in suspects.scan_text(path, text)}


@pytest.mark.parametrize("line", [
    "system (for example, creation time is not available on ext4 file systems), then\n",
    "Load host keys from a system (read-only) file.  Host keys read with\n",
])
def test_prose_system_with_a_space_before_the_parenthesis_is_not_a_shell_spawn(line: str) -> None:
    assert "shell-spawn" not in _rules("docs/api.txt".replace(".txt", ".py"), line)


@pytest.mark.parametrize("line", [
    "system(cmd);\n",
    "system ($cmd)\n",
    "system( $payload )\n",
])
def test_a_real_system_call_is_still_a_shell_spawn(line: str) -> None:
    assert "shell-spawn" in _rules("app/a.c", line)


@pytest.mark.parametrize("line", [
    "pub fn passthru(&mut self, yes: bool) -> &mut SearcherBuilder {\n",
    "pub(crate) fn passthru(&mut self, yes: bool) -> &mut SearcherTester {\n",
])
def test_a_rust_method_named_passthru_is_not_a_shell_spawn(line: str) -> None:
    assert "shell-spawn" not in _rules("src/lib.rs", line)


def test_a_php_passthru_call_is_still_a_shell_spawn() -> None:
    assert "shell-spawn" in _rules("web/a.php", "<?php passthru($cmd);\n")


def test_a_fake_downloader_written_and_made_executable_is_not_download_then_chmod() -> None:
    text = (
        "{\n  echo '#!/bin/sh'\n} > \"$TEST_BIN/wget\"\n"
        "chmod +x \"$TEST_BIN/wget\"\n"
        "cp \"$TEST_BIN/curl\" \"$TEST_BIN/wget\"\n"
    )
    assert "download-then-chmod" not in _rules("test/common.sh", text)


@pytest.mark.parametrize("text", [
    "curl -o x https://example.invalid/p\nchmod +x x\n",
    "/usr/bin/curl -o x https://example.invalid/x\nchmod +x x\n",
    "\"/usr/bin/curl\" -o x https://example.invalid/x\nchmod +x x\n",
    "curl https://example.invalid/a.sh -o /tmp/curl\nchmod +x /tmp/curl\n",
    "DL=/usr/bin/curl; $DL https://example.invalid/x -o y; chmod +x y\n",
])
def test_a_real_download_then_chmod_is_still_reported(text: str) -> None:
    assert "download-then-chmod" in _rules("bin/install.sh", text)


def test_legacy_out_rules_are_unchanged_in_number() -> None:
    assert len(R.LEGACY_OUT) == 17
