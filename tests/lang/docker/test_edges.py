"""Docker edges (rco.lang.docker.edges): COPY/ADD sources in the build context, Compose to its Dockerfiles."""
from rco.core.edges import file_edges, repo_facts


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


BASE = {"api/requirements.txt": "", "api/src/a.py": "", "api/src/b.py": "", "web/package.json": "",
        "web/src/i.js": "", "web/a.js": "", "web/b.js": "", "web/sub/c.js": "", ".env.example": "",
        "other/compose.yml": "services:\n  x:\n    image: redis\n", "common.yml": ""}


def test_copy_sources_files_directories_and_globs():
    files = dict(BASE, **{
        "Dockerfile": ("FROM python:3.12\nCOPY api/requirements.txt ./\nCOPY api/src /src\n"
                       "COPY . /all\nADD https://example.com/x.tgz /x\nCOPY --from=build /app /app\n"
                       "COPY ${SRC} /y\nCOPY missing.txt /z\n"),
        "web/Dockerfile": "FROM node:20\nCOPY package.json ./\nCOPY *.js ./\n",
    })
    assert _edges(files, "Dockerfile") == ("api/requirements.txt", "api/src/a.py", "api/src/b.py")
    # the glob stays in one directory: web/sub/c.js is not *.js
    assert _edges(files, "web/Dockerfile") == ("web/a.js", "web/b.js", "web/package.json")


def test_compose_gives_a_dockerfile_its_build_context():
    files = dict(BASE, **{
        "compose.yaml": ("services:\n  api:\n    build:\n      context: .\n      dockerfile: docker/api.Dockerfile\n"
                         "    env_file: [.env.example]\n  cache:\n    extends:\n      file: common.yml\n"
                         "      service: redis\n  web:\n    build: ./web\ninclude:\n  - other/compose.yml\n"),
        # in docker/ but built with the repo root as context, so api/src resolves from the root
        "docker/api.Dockerfile": "FROM python:3.12\nCOPY api/src /src\n",
        "web/Dockerfile": "FROM node:20\nCOPY src/ ./src/\n",
    })
    assert _edges(files, "compose.yaml") == (".env.example", "common.yml", "docker/api.Dockerfile",
                                             "other/compose.yml", "web/Dockerfile")
    assert _edges(files, "docker/api.Dockerfile") == ("api/src/a.py", "api/src/b.py")
    assert _edges(files, "web/Dockerfile") == ("web/src/i.js",)


def test_no_edge_for_comments_heredocs_or_paths_outside_the_repo():
    files = dict(BASE, Dockerfile=("FROM alpine\n# COPY api/requirements.txt /x\nCOPY ../outside /x\n"
                                   "RUN <<EOF\nCOPY api/requirements.txt /x\nEOF\nCOPY <<EOF /etc/x\nhi\nEOF\n"))
    assert _edges(files, "Dockerfile") == ()


def test_crlf_gives_the_same_edges():
    lf = dict(BASE, Dockerfile="FROM python:3.12\nCOPY api/requirements.txt \\\n     api/src ./\n")
    crlf = {k: v.replace("\n", "\r\n") for k, v in lf.items()}
    assert _edges(crlf, "Dockerfile") == _edges(lf, "Dockerfile") == (
        "api/requirements.txt", "api/src/a.py", "api/src/b.py")


def test_a_build_shared_through_an_anchor_links_its_dockerfile():
    """`build: *build` and `<<: *common` (card 1430): before, the alias read as nothing and the
    Dockerfile had no edge from the Compose file."""
    files = dict(BASE, **{
        "compose.yaml": ("x-build: &build\n  context: ./api\n  dockerfile: Dockerfile.dev\n"
                         "x-common: &common\n  env_file: [../.env.example]\n  build: ./web\n"
                         "services:\n  api:\n    build: *build\n    env_file: [.env.example]\n"
                         "  web:\n    <<: *common\n"),
        "api/Dockerfile.dev": "FROM python:3.12\nCOPY src /src\n",
        "web/Dockerfile": "FROM node:20\n",
    })
    assert _edges(files, "compose.yaml") == (".env.example", "api/Dockerfile.dev", "web/Dockerfile")
    assert _edges(files, "api/Dockerfile.dev") == ("api/src/a.py", "api/src/b.py")
