"""A contract no code of another language reaches selects every test (rco.ci.affected.unread_contract)."""
from rco.ci.affected import selection, unread_contract


def test_unread_contract_by_the_reverse_graph():
    rev = {"p/a.proto": {"p/b.proto"}, "p/b.proto": {"gen/b_pb2.py"}, "q/s.graphql": {"q/t.graphql"}}
    assert not unread_contract("p/a.proto", rev)  # through b.proto to a Python stub
    assert unread_contract("q/s.graphql", rev)  # only other contracts read it
    assert unread_contract("p/c.proto", rev)
    assert not unread_contract("tests/fixtures/x.proto", rev)  # test data
    assert not unread_contract("gen/b_pb2.py", rev)  # not a contract


def test_selection_runs_all_for_an_unread_proto_and_narrows_for_a_read_one():
    head = ["p/a.proto", "p/c.proto", "gen/a_pb2.py", "tests/test_a.py", "tests/test_b.py"]
    graph = {"gen/a_pb2.py": ("p/a.proto",), "tests/test_a.py": ("gen/a_pb2.py",)}
    s = selection(["p/a.proto"], head, [graph, graph])
    assert not s.run_all and s.tests == ("tests/test_a.py",)
    s = selection(["p/c.proto"], head, [graph, graph])
    assert s.run_all and s.reasons[0].startswith("p/c.proto: a contract no code of another language reaches")
