"""Shell and bats function spans for test selection (rco.lang.sh.testfns)."""
from rco.lang.engine import scan
from rco.lang.sh.testfns import spans, unsure


def test_bats_tests_hooks_and_functions_are_spans():
    src = 'setup() {\n  :\n}\n@test "gets a key" {\n  run get_key\n}\nget_key() {\n  echo\n}\n'
    got = {sp.name: sp.kind for sp in spans(scan(src, "sh"))}
    assert got == {"setup": "hook", "gets a key": "test", "get_key": "fn"}


def test_dynamic_dispatch_is_unsure_and_a_plain_call_is_not():
    assert unsure(scan('run $cmd\n', "sh"))
    assert not unsure(scan('run get_key\n', "sh"))
