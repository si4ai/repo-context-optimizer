"""probe:docker helpers (rco.lang.docker.env); the pass record cases are in tests/ci/test_env_matrix.py."""
from rco.lang.docker.env import compose_refs, dockerfile_refs, identity

D1 = "sha256:" + "c" * 64


def test_dockerfile_refs_skip_stages_and_scratch_and_fill_global_args():
    text = ("ARG REG=docker.io\nARG TAG\nFROM ${REG}/python:3.12 AS base\nARG REG=ignored\n"
            "FROM base AS test\nFROM --platform=$BUILDPLATFORM golang:1.22\nFROM scratch\nFROM node:${TAG}\n")
    assert dockerfile_refs(text) == ["docker.io/python:3.12", "golang:1.22", "node:${TAG}"]


def test_compose_refs_only_pulled_images():
    text = "services:\n  app:\n    build: .\n    image: me/app\n  db:\n    image: postgres:16\n"
    assert compose_refs(text) == ["postgres:16"]


def test_identity_pinned_resolved_or_none():
    calls = []

    def run(argv):
        calls.append(argv[0])
        return {"crane": None, "skopeo": D1.encode()}.get(argv[0])
    assert identity(f"python@{D1}", run) == f"python@{D1}" and calls == []
    assert identity("python:3.12", run) == f"python:3.12 {D1}" and calls == ["crane", "skopeo"]
    assert identity("x:${TAG}", run) is None
    assert identity("y:1", lambda argv: None) is None
