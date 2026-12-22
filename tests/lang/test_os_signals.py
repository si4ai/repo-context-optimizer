"""Card 1618: the per-language OS signal tables (rco.lang.os_signals)."""
from rco.lang.os_signals import scan


def test_language_tables():
    assert scan("python", "import subprocess\n")[0]
    assert scan("python", "x = 1\n") == ([], [])
    assert scan("go", "//go:build windows\npackage a\n")[1][0][0] == frozenset(("windows",))
    assert scan("go", "//go:build darwin\npackage a\n")[1][0][0] == frozenset(("macos",))
    assert scan("rust", "#![cfg(target_os = \"macos\")]\n")[1][0][0] == frozenset(("macos",))
    assert scan("js", "require('child_process')\n")[0]
    assert scan("c", "#ifdef _WIN32\n#endif\n")[1][0][0] == frozenset(("windows",))
    assert scan("java", "class A { ProcessBuilder b; }\n")[0]
    assert scan("cobol", "IDENTIFICATION DIVISION.\n") == ([], [])
