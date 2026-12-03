"""Docker and Compose test selection on tests/fixtures/docker_select: zero misses against the full suite (card 1430).

TRUTH is what pytest showed: each mutation was applied to the fixture and
the whole suite ran; a test file that failed must be selected. The fixture
keeps its tests as checks/X_check.py and the repo built here names them
tests/test_X.py, so this repo's own selection does not count them.

The Compose file shares its build through an anchor (`<<: *app`). With CI
that runs the tests in Compose, every Docker change runs every test; with
none, a Docker change selects the tests that read it, and a change no test
can see (the env file, a worker no test imports) selects none.
"""
import re
from pathlib import Path

from rco.ci.affected import affected
from rco.core import fixture

HERE = Path(__file__).resolve().parents[2] / "fixtures" / "docker_select"
# file -> (text replaced, replacement, test files pytest failed with that change)
TRUTH = {"deploy/app.Dockerfile": ("EXPOSE 8000", "EXPOSE 9000", ("tests/test_dockerfile.py",)),
         "compose.yaml": ("image: postgres:16", "image: postgres:17", ("tests/test_compose.py",)),
         "config/app.env": ("PORT=8000", "PORT=9000", ()),
         "app/main.py": ('"hi"', '"hello"', ("tests/test_main.py",)),
         "app/worker.py": ("return 1", "return 2", ())}
CI = {".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      - run: docker compose run api pytest\n"}


def _files() -> dict[str, bytes]:
    out = {}
    for p in sorted(HERE.rglob("*")):
        if p.is_file():
            rel = p.relative_to(HERE).as_posix()
            m = re.fullmatch(r"checks/(\w+)_check\.py", rel)
            out[f"tests/test_{m.group(1)}.py" if m else rel] = p.read_bytes()
    return out


def _misses(tmp_path, extra: dict[str, str]) -> tuple[list, dict]:
    files = _files()
    files.update({k: v.encode() for k, v in extra.items()})
    repo, base = fixture.make_repo(tmp_path / "docker_select", files)
    misses, got = [], {}
    for path, (old, new, failed) in TRUTH.items():
        text = files[path].decode()
        assert old in text, path
        head = fixture.commit(repo, {path: text.replace(old, new)}, message=path)
        r = affected(repo, base, head)
        got[path] = "all" if r.run_all else r.tests
        if not r.run_all:
            misses += [(path, f) for f in sorted(set(failed) - set(r.tests))]
        fixture.git(repo, "reset", "-q", "--hard", base)
    return misses, got


def test_docker_selection_has_zero_misses_without_container_ci(tmp_path):
    misses, got = _misses(tmp_path, {})
    assert misses == []
    assert got == {"deploy/app.Dockerfile": ("tests/test_dockerfile.py",), "compose.yaml": ("tests/test_compose.py",),
                   "config/app.env": (), "app/main.py": ("tests/test_main.py",), "app/worker.py": ()}


def test_ci_that_runs_the_tests_in_compose_runs_every_test_for_a_docker_change(tmp_path):
    misses, got = _misses(tmp_path, CI)
    assert misses == []
    assert got["deploy/app.Dockerfile"] == got["compose.yaml"] == "all"
    assert got["app/main.py"] == ("tests/test_main.py",)
