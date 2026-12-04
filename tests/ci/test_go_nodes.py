"""Go test-function selection (rco.ci.go_nodes, used by select_nodes)."""
from rco.ci.nodes import select_nodes

LIB = b"""package lib

func Open() *Store { return &Store{} }

func (s *Store) Get(key string) string { return key }

func (s *Store) Put(key, val string) {}
"""

LIB2 = b"""package lib

func Open() *Store { return &Store{Name: "x"} }

func (s *Store) Get(key string) string { return key }

func (s *Store) Put(key, val string) {}
"""

TEST = b"""package lib

import "testing"

func TestGet(t *testing.T) { Open().Get("k") }

func TestPut(t *testing.T) { (&Store{}).Put("k", "v") }
"""

TEST2 = b"""package lib

import "testing"

func TestGet(t *testing.T) { Open().Get("k") }

func TestPut(t *testing.T) { (&Store{}).Put("k", "v") }

func TestExtra(t *testing.T) { Open() }
"""


def _sel(changed, tests, files, base, head):
    return select_nodes(list(changed), list(tests), list(files), base, head, {})


def test_a_changed_go_func_selects_only_the_tests_that_name_it():
    files = ["lib.go", "lib_test.go"]
    base = {"lib.go": LIB, "lib_test.go": TEST}
    head = {"lib.go": LIB2, "lib_test.go": TEST}
    n = _sel(["lib.go"], ["lib_test.go"], files, base, head)
    assert n.nodes == ("lib_test.go::TestGet",)
    assert "lib_test.go::TestPut" not in n.nodes


def test_a_changed_test_func_is_selected():
    files = ["lib_test.go"]
    base = {"lib_test.go": TEST}
    head = {"lib_test.go": TEST2}
    n = _sel(["lib_test.go"], ["lib_test.go"], files, base, head)
    assert n.nodes == ("lib_test.go::TestExtra",)


def test_an_unrelated_go_test_file_is_not_selected():
    files = ["lib.go", "lib_test.go", "other_test.go"]
    base = {"lib.go": LIB, "lib_test.go": TEST, "other_test.go": b"package o\nfunc TestX(t *testing.T) {}\n"}
    head = {"lib.go": LIB2, "lib_test.go": TEST, "other_test.go": base["other_test.go"]}
    n = _sel(["lib.go"], ["lib_test.go", "other_test.go"], files, base, head)
    assert n.nodes == ("lib_test.go::TestGet", "other_test.go")


def test_python_selection_is_unchanged():
    lib = b"def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n"
    lib2 = b"def add(a, b):\n    return a + b + 0\n\ndef mul(a, b):\n    return a * b\n"
    test = b"from lib import add, mul\n\ndef test_add():\n    assert add(1, 2) == 3\n\ndef test_mul():\n    assert mul(2, 3) == 6\n"
    n = _sel(["lib.py"], ["test_lib.py"], ["lib.py", "test_lib.py"],
             {"lib.py": lib, "test_lib.py": test},
             {"lib.py": lib2, "test_lib.py": test})
    assert n.nodes == ("test_lib.py::test_add",)
