"""`rco tests` node selection costs a test file its own units, not every tainted name (card 1480).

Cold, a large Python suite took four times as long in 0.2.2 as in 0.2.1: each test file's
taint began with a pass over every name any change reached, a regex scan ran per key, and
every unit was walked once per question asked of it. These tests pin the shape of the fix
by counting work, not seconds, so they hold on any machine.
"""
import random
import re

from rco.ci import nodes
from rco.ci.nodes import _BUILTIN_METHODS, _reach_direct, _regrow, key_hits, select_nodes


def _key_hits_by_regex(keys, text):
    """key_hits as it was defined before the token and find shortcuts."""
    for k in keys:
        pre = "" if k.startswith(".") else r"(?<![\w])"
        if re.search(pre + re.escape(k) + r"(?![\w])", text):
            return True
    return False


def test_key_hits_agrees_with_its_regex_definition():
    rnd = random.Random(1480)
    pieces = list("ab._/-1 \u00e9") + ["kotlin", "go", ".kt", "x_", "admin/"]

    def text(n):
        return "".join(rnd.choice(pieces) for _ in range(rnd.randint(0, n)))
    for _ in range(4000):
        keys = [text(6) for _ in range(rnd.randint(1, 3))]
        body = text(30)
        assert key_hits(keys, body) == _key_hits_by_regex(keys, body), (keys, body)
        assert key_hits(keys, body, frozenset(re.findall(r"\w+", body))) == _key_hits_by_regex(keys, body)


def test_key_hits_wants_a_whole_token_or_a_suffix():
    assert key_hits(["kotlin"], "uses kotlin here") and not key_hits(["kotlin"], "kotlinx")
    assert key_hits([".kt"], "a.kt") and key_hits([".kt"], "xx.kt, y") and not key_hits([".kt"], "a.ktx")
    assert key_hits(["admin/"], "path admin/ ok") and not key_hits(["admin/"], "superadmin/")


def test_regrow_equals_a_fresh_expansion_of_the_changed_set():
    rnd = random.Random(1481)
    names = [*"abcdefgh", *("." + c for c in "abcdefgh"), "?a", "?b", ".?a", "m.n:a", "get", ".get", "index"]
    attrs = frozenset({".b", ".c"})
    assert ".get" in _BUILTIN_METHODS
    for cautious in (True, False):
        for _ in range(500):
            tainted = {n for n in names if rnd.random() < 0.6}
            dropped = {n for n in tainted if rnd.random() < 0.3}
            added = {n for n in names if rnd.random() < 0.2}
            got = _regrow(_reach_direct(tainted, cautious, attrs), tainted, dropped, added, cautious, attrs)
            assert got == _reach_direct((tainted - dropped) | added, cautious, attrs), (
                cautious, tainted, dropped, added)


def _synthetic(tests: int, names: int = 300):
    """lib.py is a chain f0 -> f1 -> ... so a change to the last function taints every name."""
    lib = "".join(f"def f{i}():\n    return f{i + 1}()\n\n\n" for i in range(names - 1))
    lib += f"def f{names - 1}():\n    return 1\n"
    head = lib.replace("return 1\n", "return 2\n").encode()
    base = lib.encode()
    paths = [f"tests/test_t{i}.py" for i in range(tests)]
    body = b"from lib import f0\n\n\ndef test_it():\n    assert f0()\n"
    src = {"lib.py": base, **{p: body for p in paths}}
    return (["lib.py"], paths, ["lib.py", *paths], src, {**src, "lib.py": head},
            {"lib.py": set(paths)})


def _names_expanded(monkeypatch, tests: int) -> tuple[int, tuple[str, ...]]:
    seen = [0]

    def counted(binds, cautious, attrs=frozenset()):
        binds = list(binds)
        seen[0] += len(binds)
        return _reach_direct(binds, cautious, attrs)
    from rco.ci.nodes import facts as nodes_facts, reach as nodes_reach, select as nodes_select
    for mod in (nodes_reach, nodes_facts, nodes_select):
        monkeypatch.setattr(mod, "_reach_direct", counted)
    return seen, select_nodes(*_synthetic(tests)).nodes


def test_each_test_file_adds_work_for_its_own_units_not_for_every_tainted_name(monkeypatch):
    few, nodes_few = _names_expanded(monkeypatch, 10)
    many, nodes_many = _names_expanded(monkeypatch, 40)
    assert len(nodes_few) == 10 and len(nodes_many) == 40  # each test reaches the change
    # 30 more test files. Seeding each test's taint with all ~300 tainted names costs about
    # 30 x 300 expansions; its own handful of units costs a few per file.
    assert many[0] - few[0] < 30 * 20
