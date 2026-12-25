"""Swift `\\(...)` interpolation names (rco.lang.swift.interp)."""
from rco.lang.engine import scan
from rco.lang.swift.interp import names_code


def test_names_inside_swift_interpolations_are_visible():
    s = scan('let x = "a \\\\(get(k)) b"\nlet y = "plain put"\n', "swift")
    got = names_code(s)
    assert "get" in got and "put" not in got
