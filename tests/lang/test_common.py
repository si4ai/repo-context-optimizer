"""Shared tree helpers (rco.lang.common): a polyglot map is stable and redacted."""
from pathlib import Path

from rco.core import build, canon, fixture
from rco.core.render import map_markdown

HERE = Path(__file__).resolve().parents[1]

FIX = HERE / "fixtures" / "polyglot_basic"


def test_polyglot_map_is_byte_identical_twice(tmp_path):
    files = {p.relative_to(FIX).as_posix(): p.read_bytes()
             for p in sorted(FIX.rglob("*")) if p.is_file()}
    repo, sha = fixture.make_repo(tmp_path / "poly", files)
    a = canon.canonical_json(canon.map_to_obj(build.build_map(repo, sha)))
    b = canon.canonical_json(canon.map_to_obj(build.build_map(repo, sha)))
    assert a == b
    md = map_markdown(build.build_map(repo, sha))
    assert "fn new(id: JobId, name: &'a str) -> Self" in md
    assert "func New(addr string) *Server" in md
    assert "async function getJob(" in md


def test_secrets_in_other_languages_are_redacted(tmp_path):
    token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    repo, sha = fixture.make_repo(tmp_path / "s", {
        "web/k.js": f'const API_KEY = "{token}";\nexport function g(t = "{token}") {{}}\n',
        "svc/k.go": f'package svc\nconst Token = "{token}"\n',
        "ops/k.sh": f"GITHUB_TOKEN={token}\n",
    })
    out = canon.canonical_json(canon.map_to_obj(build.build_map(repo, sha)))
    assert token.encode() not in out
