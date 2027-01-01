"""canonical ProtocolSpec: stable transition ids, edges, and declared checks."""
from rco.conform import manifest as mf
from rco.conform.spec import Check, ProtocolSpec, SpecTransition


def test_spec_lookup_edges_and_checks():
    spec = ProtocolSpec(
        "publish",
        ("old", "new"),
        (SpecTransition("cas", "old", "new", "publish", ("src/update.py:publish",)),),
        ("monotonic",),
        (Check("p1"), Check("mutant", "violation")),
    )
    assert spec.transition("cas").anchors == ("src/update.py:publish",)
    assert spec.transition("missing") is None
    assert spec.edges() == frozenset({("old", "publish", "new")})
    assert [c.expect for c in spec.checks] == ["pass", "violation"]


def test_manifest_builds_the_canonical_spec():
    m = mf.loads('[protocol.p]\nstates = ["a", "b"]\n'
                 '[[protocol.p.transitions]]\nid = "t"\nfrom = "a"\nto = "b"\noperation = "go"\n')
    spec = m.protocol("p").spec
    assert spec.name == "p" and spec.states == ("a", "b")
    assert spec.edges() == frozenset({("a", "go", "b")})
