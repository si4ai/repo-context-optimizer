"""Shared text helpers of the command, flag and route extractors."""
from rco.core.model import Kind
from rco.lang import cmdtext


def test_strings_reads_both_quote_styles_in_order():
    assert cmdtext.strings("""f("a b", 1, 'd e', x)""") == ["a b", "d e"]


def test_split_commas_keeps_brackets_and_quotes_whole():
    got = cmdtext.split_commas('1, "a,b", f(x, y), new[] {1, 2}, List<int, int> z')
    assert got == ["1", '"a,b"', "f(x, y)", "new[] {1, 2}", "List<int, int> z"]


def test_a_less_than_sign_is_not_a_bracket():
    assert cmdtext.split_commas("a < b, c") == ["a < b", "c"]


def test_kebab_and_join_path():
    assert cmdtext.kebab("HelpCmd") == "help-cmd" and cmdtext.kebab("snake_case") == "snake-case"
    assert cmdtext.join_path("/api/", "u/", "/{id}") == "/api/u/{id}"
    assert cmdtext.join_path("", "") == "/"


def test_route_names_the_verb_in_upper_case_and_unique_drops_repeats():
    a = cmdtext.route("get", "/x")
    assert a.kind is Kind.ROUTE and a.name == "GET /x"
    assert cmdtext.unique([a, cmdtext.route("GET", "/x"), cmdtext.route("POST", "/x")]) == [a, cmdtext.route("POST", "/x")]
