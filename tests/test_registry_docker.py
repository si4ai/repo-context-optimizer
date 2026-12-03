"""Docker spec (rco.registry): picked by file name, no build manifest, and its `rco tests` rule."""
import pytest

from rco.ci.affected import NO_BUILD_FILES, affected, is_ci, is_code, is_test, selection
from rco.extract import EXTRACTORS
from rco.registry import lang_of, pick


@pytest.mark.parametrize("path", ["Dockerfile", "svc/Dockerfile", "Dockerfile.dev", "Dockerfile-test",
                                  "ci/api.Dockerfile", "ops/x.dockerfile", "Containerfile",
                                  "compose.yaml", "compose.yml", "compose.override.yaml",
                                  "docker-compose.yml", "deploy/docker-compose.prod.yaml"])
def test_docker_files_are_picked_by_name(path):
    assert lang_of(path) == "docker" and is_code(path) and not is_test(path)


def test_other_yaml_and_lookalikes_are_not_docker():
    for path in ("a.yaml", ".github/workflows/ci.yml", "compose.json", "mydockerfile.txt", ".dockerignore"):
        assert lang_of(path) != "docker", path
    assert lang_of("src/app.py") == "python"  # the suffix still picks every other language


def test_docker_is_registered_with_no_build_manifest_and_no_calls():
    assert "docker" in [e.name for e in EXTRACTORS] and "docker" in NO_BUILD_FILES
    d = pick("docker")
    assert d.calls("RUN make test") == set() and d.decls == () and d.ci_infra


HEAD = ["Dockerfile", "deploy/compose.yaml", "src/app.py", "tests/test_app.py", "tests/fixtures/Dockerfile"]
GRAPH = [{"tests/test_app.py": ("src/app.py",), "Dockerfile": ("src/app.py",)}]
PLAIN = [{"tests/test_app.py": b"from src.app import run\n", "src/app.py": b"def run(): pass\n"}]


def test_ci_that_uses_containers_makes_a_docker_change_run_every_test():
    ci = b"jobs:\n  test:\n    steps:\n      - run: docker build -t app . && docker run app pytest\n"
    s = selection(["Dockerfile"], HEAD, GRAPH, sources=PLAIN, ci=ci)
    assert s.run_all and s.reasons == ("Dockerfile: the CI config or Makefile uses docker, "
                                       "so the tests may run in the image it builds",)
    assert selection(["deploy/compose.yaml"], HEAD, GRAPH, sources=PLAIN, ci=b"podman-compose up\n").run_all


def test_a_test_file_that_uses_containers_does_too():
    src = [dict(PLAIN[0], **{"tests/test_app.py": b"from testcontainers.core.image import DockerImage\n"})]
    s = selection(["Dockerfile"], HEAD, GRAPH, sources=src)
    assert s.run_all and "tests/test_app.py uses testcontainers" in s.reasons[0]


def test_a_deploy_only_dockerfile_selects_only_its_readers():
    s = selection(["Dockerfile"], HEAD, GRAPH, sources=PLAIN, ci=b"run: pytest -q\n")
    assert not s.run_all and s.tests == ()  # no test imports or names it
    named = [dict(PLAIN[0], **{"tests/test_build.py": b"open('Dockerfile').read()\n"})]
    s = selection(["Dockerfile"], [*HEAD, "tests/test_build.py"], GRAPH, sources=named)
    assert not s.run_all and s.tests == ("tests/test_build.py",)


def test_a_fixture_dockerfile_is_test_data():
    s = selection(["tests/fixtures/Dockerfile"], HEAD, GRAPH, sources=PLAIN, ci=b"docker build .\n")
    assert not s.run_all


def test_ci_files_are_the_ones_listed():
    for p in (".github/workflows/ci.yml", ".gitlab-ci.yml", "Makefile", "Jenkinsfile", ".circleci/config.yml"):
        assert is_ci(p), p
    assert not is_ci("src/Makefile") and not is_ci("docs/ci.yml")


def test_affected_reads_the_ci_config_at_head(tmp_path):
    from tests.ci.test_passed import git, write
    repo = tmp_path / "r"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    c0 = write(repo, {"src/app.py": "def run(): pass\n", "tests/test_app.py": "from src.app import run\n",
                      "Dockerfile": "FROM python:3.12\nCOPY src /src\n"}, "base")
    c1 = write(repo, {"Dockerfile": "FROM python:3.13\nCOPY src /src\n"}, "bump")
    assert affected(repo, c0, c1).select == "none"  # no CI uses containers: a deploy image
    c2 = write(repo, {".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n"
                                                   "      - run: docker compose run tests\n"}, "ci")
    c3 = write(repo, {"Dockerfile": "FROM python:3.14\nCOPY src /src\n"}, "bump again")
    r = affected(repo, c2, c3)
    assert r.run_all and r.reasons == ("Dockerfile: the CI config or Makefile uses docker, "
                                       "so the tests may run in the image it builds",)
