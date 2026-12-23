"""Docker code contract (rco.lang.docker.extract): Dockerfile stages and Compose services."""
from rco.core.model import Kind, SourceFile
from rco.lang.docker.extract import DockerExtractor

MULTI = '''\
# syntax=docker/dockerfile:1
# The api image.
ARG PY=3.12
FROM python:${PY}-slim AS build
ENV PIP_NO_CACHE_DIR=1 \\
    APP=/app
WORKDIR /app
COPY api/requirements.txt ./
RUN pip install -r requirements.txt && \\
    # a comment inside a continuation
    echo done
FROM build AS test
COPY --from=build /app /app
RUN <<EOF
FROM not-a-stage
EOF
CMD ["pytest", "-q"]
FROM scratch
ENTRYPOINT ["/app"]
'''


def _nodes(path, text):
    (mod,) = DockerExtractor().extract(SourceFile(path, "b", text.encode()))
    return mod


def _kids(n):
    return {(c.kind, c.name): c for c in n.children}


def test_stages_base_images_and_the_header_doc_after_directives():
    mod = _nodes("Dockerfile", MULTI)
    assert dict(mod.attrs) == {"format": "dockerfile", "lang": "docker"}
    assert mod.doc == "The api image."
    top = _kids(mod)
    assert dict(top[(Kind.CONSTANT, "PY")].attrs) == {"kind": "arg", "value": "3.12"}
    build, test, last = top[(Kind.CLASS, "build")], top[(Kind.CLASS, "test")], top[(Kind.CLASS, "stage2")]
    assert build.sig == "python:${PY}-slim" and dict(build.attrs)["kind"] == "stage"
    assert dict(test.attrs) == {"base": "build", "kind": "stage", "stage": "1"}
    assert last.sig == "scratch"
    assert (Kind.CLASS, "not-a-stage") not in top and (Kind.CLASS, "stage3") not in top  # heredoc body


def test_instructions_inside_a_stage():
    top = _kids(_nodes("Dockerfile", MULTI))
    b = _kids(top[(Kind.CLASS, "build")])
    assert dict(b[(Kind.CONSTANT, "APP")].attrs) == {"kind": "env", "value": "/app"}
    assert dict(b[(Kind.CONSTANT, "PIP_NO_CACHE_DIR")].attrs)["value"] == "1"
    assert b[(Kind.FIELD, "COPY api/requirements.txt")].sig == "./"
    assert (Kind.FIELD, "WORKDIR /app") in b
    assert (Kind.FIELD, "RUN pip install -r requirements.txt && echo done") in b
    t = _kids(top[(Kind.CLASS, "test")])
    assert dict(t[(Kind.FIELD, "COPY /app")].attrs) == {"from": "build", "kind": "copy"}
    assert t[(Kind.FUNCTION, "CMD")].sig == '["pytest", "-q"]'
    assert _kids(top[(Kind.CLASS, "stage2")])[(Kind.FUNCTION, "ENTRYPOINT")].sig == '["/app"]'


def test_backtick_escape_directive_joins_lines():
    text = "# escape=`\nFROM mcr.example/windows:ltsc2022\nRUN a `\n    b\n"
    (stage,) = _nodes("win.Dockerfile", text).children
    assert {c.name for c in stage.children} == {"RUN a b"}


COMPOSE = '''\
# Local stack.
services:
  api:
    build:
      context: .
      dockerfile: docker/api.Dockerfile
      target: test
    depends_on: [db, cache]
    env_file:
      - .env.example
  web:
    build: ./web
    depends_on:
      db:
        condition: service_healthy
  db:
    image: "postgres:16"
    command: |
      postgres -c fsync=off
      image: not-a-key
  cache:
    extends:
      file: common.yml
      service: redis
include:
  - other/compose.yml
'''


def test_compose_services_build_image_and_depends_on():
    mod = _nodes("compose.yaml", COMPOSE)
    assert dict(mod.attrs)["format"] == "compose" and mod.doc == "Local stack."
    top = _kids(mod)
    api = top[(Kind.CLASS, "api")]
    assert api.sig == "build ." and dict(api.attrs) == {"kind": "service"}
    a = _kids(api)
    assert dict(a[(Kind.FIELD, "build")].attrs) == {"context": ".", "dockerfile": "docker/api.Dockerfile",
                                                     "target": "test"}
    assert dict(a[(Kind.FIELD, "depends_on")].attrs)["value"] == "db, cache"
    assert dict(a[(Kind.FIELD, "env_file")].attrs)["value"] == ".env.example"
    assert dict(_kids(top[(Kind.CLASS, "web")])[(Kind.FIELD, "depends_on")].attrs)["value"] == "db"
    db = top[(Kind.CLASS, "db")]
    assert db.sig == "postgres:16" and list(_kids(db)) == [(Kind.FIELD, "image")]  # block text skipped
    assert dict(_kids(top[(Kind.CLASS, "cache")])[(Kind.FIELD, "extends")].attrs)["value"] == "common.yml:redis"
    assert dict(top[(Kind.FIELD, "include")].attrs)["value"] == "other/compose.yml"


def test_crlf_gives_the_same_tree():
    for path, text in (("Dockerfile", MULTI), ("docker-compose.yml", COMPOSE)):
        assert _nodes(path, text.replace("\n", "\r\n")).children == _nodes(path, text).children


def test_a_file_it_cannot_follow_still_shows_by_path():
    mod = _nodes("compose.yml", "services: [not, a, map]\n")
    assert mod.kind is Kind.SRCMODULE and mod.children == ()
    assert _nodes("Dockerfile", "not an instruction line ???\n").children == ()


COMMENTED = '''\
# syntax=docker/dockerfile:1
# The build stage.
FROM python:3.12 AS build
# Where the app lives.
WORKDIR /app
ENV PORT=8080
# Not a doc: a blank line follows.

CMD ["run"]
# Start it.
CMD ["python", "-m", "tool"]
'''


def test_comment_lines_above_an_instruction_are_its_doc():
    (mod,) = DockerExtractor().extract(SourceFile("Dockerfile", "0", COMMENTED.encode()))
    stage = mod.children[0]
    assert mod.doc == "The build stage." and stage.doc == "The build stage."
    assert [(c.name, c.doc) for c in stage.children] == [
        ("WORKDIR /app", "Where the app lives."), ("PORT", ""), ("CMD", "")]
