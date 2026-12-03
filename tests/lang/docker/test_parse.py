"""Dockerfile and Compose readers (rco.lang.docker.parse)."""
from rco.lang.docker.parse import flags, instructions, is_compose, is_dockerfile, pairs, substitute, yaml_load


def test_names():
    assert is_dockerfile("a/Dockerfile.prod") and is_dockerfile("api.Dockerfile")
    assert is_compose("docker-compose.ci.yaml") and not is_dockerfile("docker-compose.ci.yaml")
    assert not is_dockerfile("Dockerfile/README.md") and not is_compose("composer.json")


def test_instructions_continuations_comments_and_heredocs():
    text = "FROM a\nRUN x \\\n\n  # note\n  y\nRUN <<-EOT bash\n\tFROM b\n\tEOT\nCMD z\n"
    got = [(i.word, i.args, i.line) for i in instructions(text)]
    assert got == [("FROM", "a", 1), ("RUN", "x y", 2), ("RUN", "<<-EOT bash", 6), ("CMD", "z", 9)]


def test_flags_pairs_and_json_form():
    assert flags('--from=build --chown=1:1 /a /b') == ({"from": "build", "chown": "1:1"}, ["/a", "/b"])
    assert flags('["a b", "c"]') == ({}, ["a b", "c"])
    assert pairs('A=1 B="two words"') == [("A", "1"), ("B", "two words")]
    assert pairs("LEGACY one two") == [("LEGACY", "one two")]


def test_substitute_defaults_and_unknown_names():
    vals = {"PY": "3.12", "EMPTY": ""}
    assert substitute("python:${PY}-slim", vals) == "python:3.12-slim"
    assert substitute("$PY ${EMPTY:-d} ${NOPE:-x} ${PY:+set} ${NOPE}", vals) == "3.12 d x set ${NOPE}"


def test_yaml_maps_sequences_flow_and_skipped_block_text():
    doc = yaml_load("x-common: &c\n  a: 1\nservices:\n  s:\n    <<: *c\n    ports:\n      - \"80:80\"\n"
                    "    labels: {a: b, c: d}\n    command: >-\n      run: this\n    list:\n    - one\n"
                    "    - two: 2\n      three: 3\n")
    s = doc["services"]["s"]
    assert s["ports"] == ["80:80"] and s["labels"] == {"a": "b", "c": "d"} and "run" not in s
    assert s["list"] == ["one", {"two": "2", "three": "3"}]
    assert doc["x-common"] == {"a": "1"}
