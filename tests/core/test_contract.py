"""card 1360: changed names and call sites live in rco.core.contract, shared with the meter."""
from rco.core import contract
from rco.measure import meter

V1 = "def add(a: int, b: int) -> int:\n    return a + b\n"
V2 = "def add(a: int, b: int, c: int = 0) -> int:\n    return a + b + c\n"
USE = "from pkg.lib import add\n\n\ndef run() -> int:\n    return add(1, 2)\n"


def test_meter_uses_the_same_functions():
    assert meter.public_contract is contract.public_contract
    assert meter.changed_names is contract.changed_names
    assert meter.call_sites is contract.call_sites


def test_changed_names_and_call_sites():
    assert "add" in contract.changed_names("pkg/lib.py", V1.encode(), V2.encode())
    assert contract.changed_names("pkg/lib.py", V1.encode(), V1.encode()) == frozenset()
    assert contract.call_sites(USE, ["add", "x", "missing"]) == ("add",)


def test_first_use_gives_line_number_and_stripped_line():
    assert contract.first_use(USE, "add") == (1, "from pkg.lib import add")
    assert contract.first_use("x = 1\n    y = adder(2)\n    z = add(3)\n", "add") == (3, "z = add(3)")
    assert contract.first_use(USE, "missing") is None
