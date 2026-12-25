"""Ruby `#{...}` interpolation names (rco.lang.ruby.interp)."""
from rco.lang.engine import scan
from rco.lang.ruby.interp import names_code


def test_names_inside_ruby_interpolations_are_visible():
    s = scan('x = "a #{get(k)} b"\ny = "plain put"\n# #{comment}\n', "ruby")
    got = names_code(s)
    assert "get" in got and "put" not in got and "comment" not in got
