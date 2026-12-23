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


def test_a_file_wrapped_in_one_brace_group_keeps_its_functions():
    """nvm.sh is `{ ... }` from its first code line to its last (card 1423 shell finding)."""
    text = ("# Node Version Manager\n{ # this ensures the entire script is downloaded #\n"
            "NVM_DIR=/x\nnvm_has() {\n  command -v \"${1-}\" >/dev/null 2>&1\n}\n"
            "nvm_echo() {\n  printf %s \"$*\"\n}\n}\n")
    flat = _flat(_nodes(ShellExtractor(), "nvm.sh", text))
    assert {"nvm_has", "nvm_echo", "NVM_DIR"} <= set(flat)


def test_a_group_that_is_not_the_whole_file_is_left_alone():
    text = "a() {\n  echo a\n}\n{ echo group; }\nb() {\n  echo b\n}\n"
    flat = _flat(_nodes(ShellExtractor(), "x.sh", text))
    assert {"a", "b"} <= set(flat)


def test_quotes_inside_a_command_substitution_do_not_end_the_string():
    text = ("a() {\n  I=\"$(which \"$X\") ($(t \"$X\" | sed -e \"s/\\`|'//g\"))\"\n}\n"
            "b() {\n  echo b\n}\n")
    assert {"a", "b"} <= set(_flat(_nodes(ShellExtractor(), "x.sh", text)))


def test_an_escaped_quote_in_a_case_pattern_opens_no_string():
    text = ("a() {\n  case \"$1\" in\n    *\\`* | *\\\\* | *\\'* | *\\(* | *' '* ) return 1 ;;\n  esac\n}\n"
            "b() {\n  echo b\n}\n")
    assert {"a", "b"} <= set(_flat(_nodes(ShellExtractor(), "x.sh", text)))


def test_a_shell_function_shows_the_positional_parameters_its_body_reads():
    text = (
        "none() {\n  echo hi\n}\n"
        "plain() {\n  echo \"$1\" \"$2\"\n}\n"
        "named() {\n  local url=\"$1\"\n  dest=${2:-out}\n  echo \"$url\" \"$dest\"\n}\n"
        "rest() {\n  local cmd=$1\n  shift\n  for x in \"$@\"; do :; done\n}\n"
        "count() {\n  echo ${#1} $# $0\n}\n"
        "function sub { echo \"$3\"; }\n"
    )
    got = {n.name: n.sig for n in _nodes(ShellExtractor(), "a.sh", text)[0].children}
    assert got == {"none": "()", "plain": "($1, $2)", "named": "(url, dest)", "rest": "(cmd, $@)",
                   "count": "()", "sub": "($1, $2, $3)"}
