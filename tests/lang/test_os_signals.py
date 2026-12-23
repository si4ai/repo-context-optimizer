"""Cards 1618 and 1625: the per-language OS signal tables (rco.lang.os_signals)."""
from rco.lang.os_signals import scan, scan_spawn


def test_language_tables():
    assert scan("python", "import socket\n")[0]
    assert scan("python", "subprocess.run('ls', shell=True)\n")[0]
    assert scan("python", "import subprocess\n") == ([], [])  # a plain spawn is the weak tier
    assert scan("python", "x = 1\n") == ([], [])
    assert scan("go", "//go:build windows\npackage a\n")[1][0][0] == frozenset(("windows",))
    assert scan("go", "//go:build darwin\npackage a\n")[1][0][0] == frozenset(("macos",))
    assert scan("rust", "#![cfg(target_os = \"macos\")]\n")[1][0][0] == frozenset(("macos",))
    assert scan("js", "require('child_process')\n") == ([], [])
    assert scan("js", "cp.exec('ls', { shell: true })\n")[0]
    assert scan("c", "#ifdef _WIN32\n#endif\n")[1][0][0] == frozenset(("windows",))
    assert scan("java", "class A { ProcessBuilder b; }\n") == ([], [])
    assert scan("cobol", "IDENTIFICATION DIVISION.\n") == ([], [])


def test_spawn_signals_name_a_plain_program_spawn_in_each_language():
    for lang, text in (
        ("python", "import subprocess\n"), ("python", "from subprocess import run\n"),
        ("js", "const cp = require('child_process');\n"), ("go", "import \"os/exec\"\n"),
        ("rust", "use std::process::Command;\n"), ("java", "new ProcessBuilder(cmd);\n"),
        ("kotlin", "ProcessBuilder(cmd)\n"), ("csharp", "Process.Start(\"tool\");\n"),
        ("ruby", "require 'open3'\nOpen3.capture2('ls')\n"), ("swift", "let p = Process()\n"),
    ):
        assert scan_spawn(lang, text), (lang, text)
    assert scan_spawn("python", "x = 1\n") == []
    assert scan_spawn("python", "subprocess.run('ls', shell=True)\n") == []  # no import line: not the spawn tier
    assert scan_spawn("cobol", "IDENTIFICATION DIVISION.\n") == []
