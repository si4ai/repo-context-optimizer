"""Shell and PowerShell code contract (rco.lang.sh.extract)."""
from pathlib import Path

from rco.lang.sh.extract import ShellExtractor
from rco.core.model import SourceFile, Tree, walk

HERE = Path(__file__).resolve().parents[2]

FIX = HERE / "fixtures" / "polyglot_basic"


def _nodes(ex, path, text):
    return ex.extract(SourceFile(path, "0", text.encode()))


def _flat(nodes):
    t = Tree("m", "", (), tuple(nodes))
    return {key.split(":", 2)[2]: n for key, n in walk(t)}


def _fix(rel):
    return (FIX / rel).read_text()


def test_shell_and_powershell_functions():
    flat = _flat(_nodes(ShellExtractor(), "scripts/deploy.sh", _fix("scripts/deploy.sh")))
    assert flat["scripts/deploy.sh"].doc == "Deploy the service to one host."
    assert flat["usage"].doc == "Print usage and exit."
    assert "push_files" in flat
    assert dict(flat["TARGET_DIR"].attrs)["value"] == "/srv/app"
    ps = _flat(_nodes(ShellExtractor(), "scripts/setup.ps1", _fix("scripts/setup.ps1")))
    assert dict(ps["scripts/setup.ps1"].attrs)["lang"] == "powershell"
    assert ps["Install-Tools"].sig == '([string]$Version = "1.0", [switch]$Force)'
    assert ps["Install-Tools"].doc == "Install the toolchain."
    assert ps["Test-Ready"].sig == "($Path)"
