"""`probe:proto` (rco.lang.proto.env): compiler versions, `absent` for a missing one, None for a failing one."""
from rco.lang.proto import env


def test_missing_compilers_are_a_value(monkeypatch, tmp_path):
    monkeypatch.setattr(env.shutil, "which", lambda tool: None)
    assert env.probe(tmp_path, lambda argv: b"never") == b"protoc: absent\0buf: absent"


def test_versions_and_the_well_known_types_beside_protoc(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    inc = tmp_path / "include" / "google" / "protobuf"
    bin_dir.mkdir()
    inc.mkdir(parents=True)
    (bin_dir / "protoc").write_text("")
    (inc / "any.proto").write_text("message Any {}")
    monkeypatch.setattr(env.shutil, "which", lambda tool: str(bin_dir / "protoc") if tool == "protoc" else None)
    out = env.probe(tmp_path, lambda argv: b"libprotoc 35.1\n")
    assert out == b"protoc: libprotoc 35.1\n\0buf: absent\0wkt any.proto\nmessage Any {}"
    (inc / "any.proto").write_text("message Any { string type_url = 1; }")
    assert env.probe(tmp_path, lambda argv: b"libprotoc 35.1\n") != out


def test_a_compiler_that_fails_is_not_detected(monkeypatch, tmp_path):
    monkeypatch.setattr(env.shutil, "which", lambda tool: "/usr/bin/" + tool)
    assert env.probe(tmp_path, lambda argv: None) is None
