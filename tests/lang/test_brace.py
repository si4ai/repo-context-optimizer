"""Brace helpers the class languages share (rco.lang.brace)."""
from rco.lang.brace import block_end, find_term, skip_angles, skip_ws, split_top
from rco.lang.engine import scan


def test_find_term_skips_nested_brackets_and_block_end_closes_the_body():
    code = scan("int f(a(b;c), d) { if (x) { y; } } z;", "java").code
    assert code[find_term(code, 0, len(code), ";{")] == "{"
    i = code.index("{")
    assert code[block_end(code, i) - 1] == "}" and code[block_end(code, i):].strip() == "z;"


def test_skip_angles_ws_and_split_top_keep_nested_generics_whole():
    code = "Map<String, List<Integer>>  x"
    j = skip_angles(code, code.index("<"), len(code))
    assert code[j:].lstrip() == "x" and code[skip_ws(code, j, len(code))] == "x"
    assert [p.strip() for p in split_top("Map<A, B> m, int n")] == ["Map<A, B> m", "int n"]
