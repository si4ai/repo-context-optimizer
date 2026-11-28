"""Shell and PowerShell import edges (rco.lang.sh.edges)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_shell_and_powershell_edges():
    files = {"ops/deploy.sh": ('#!/bin/sh\n. "$(dirname "$0")/lib.sh"\nsource scripts/env.sh\n'
                               '# source ./dead.sh\nsource "$HOME/x.sh"\n'),
             "ops/lib.sh": "", "scripts/env.sh": "", "ops/dead.sh": "",
             "ops/setup.ps1": ". $PSScriptRoot\\helpers.ps1\nImport-Module ./mods/tools.psm1\n",
             "ops/helpers.ps1": "", "ops/mods/tools.psm1": ""}
    assert _edges(files, "ops/deploy.sh") == ("ops/lib.sh", "scripts/env.sh")
    assert _edges(files, "ops/setup.ps1") == ("ops/helpers.ps1", "ops/mods/tools.psm1")


def test_shell_and_powershell_edges_survive_crlf():
    lf = {"ops/deploy.sh": '#!/bin/sh\n. "$(dirname "$0")/lib.sh"\nsource scripts/env.sh\n',
          "ops/lib.sh": "", "scripts/env.sh": "",
          "ops/setup.ps1": ". $PSScriptRoot/helpers.ps1\nImport-Module ./mods/tools.psm1\n",
          "ops/helpers.ps1": "", "ops/mods/tools.psm1": ""}
    crlf = {k: v.replace("\n", "\r\n") for k, v in lf.items()}
    for path in ("ops/deploy.sh", "ops/setup.ps1"):
        assert _edges(crlf, path) == _edges(lf, path)
    assert _edges(crlf, "ops/deploy.sh") == ("ops/lib.sh", "scripts/env.sh")
    assert _edges(crlf, "ops/setup.ps1") == ("ops/helpers.ps1", "ops/mods/tools.psm1")
