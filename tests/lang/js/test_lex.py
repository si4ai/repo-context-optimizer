"""rco.lang.js.lex: js scanner rules, run through rco.lang.engine.scan."""
from rco.lang.engine import scan
from rco.lang.js.lex import LEXER


def test_the_engine_runs_these_rules():
    assert LEXER.name == "js"


def test_a_regex_after_an_operator_and_division_after_a_value():
    s = scan("const r = /{[/]/; const d = a / b / c;\n", "js")
    assert "{" not in s.code and "a / b / c" in s.code


def test_a_template_holds_code_with_its_own_strings():
    s = scan("const t = `x ${ f('`') + { a: 1 }.a } y`; function g() {}\n", "js")
    assert s.code.count("{") == 1 and "function g() {}" in s.code
