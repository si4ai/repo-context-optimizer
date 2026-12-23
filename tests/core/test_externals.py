"""rco map --imports and the external-import store (rco.core.externals, card 1623)."""
from __future__ import annotations

import collections
import json

import pytest

from rco import cli
from rco.core import fixture, gitread, memo
from rco.core.edges import file_edges, file_externals, repo_facts

FILES = {
    "go.mod": "module example.com/app\n",
    "main.go": 'package main\nimport (\n\t"net/http"\n\t"example.com/app/util"\n)\n',
    "util/u.go": "package util\n",
    "pkg/__init__.py": "",
    "pkg/core.py": "import jwt\nimport os\nfrom pkg import use\n",
    "pkg/use.py": "import redis\n",
    "web/app.ts": 'import express from "express";\nimport { x } from "./x";\n',
    "web/x.ts": "export const x = 1;\n",
    "package.json": '{"name": "web"}',
    "README.md": "# app\n",
}
WANT = {"main.go": ["net/http"], "pkg/core.py": ["jwt", "os"], "pkg/use.py": ["redis"], "web/app.ts": ["express"]}


@pytest.fixture
def repo(tmp_path):
    root, _ = fixture.make_repo(tmp_path / "r", FILES)
    return root


@pytest.fixture
def reads(monkeypatch):
    got: list[str] = []
    real = gitread._read_blobs

    def counted(r, want):
        got.extend(want)
        return real(r, want)

    monkeypatch.setattr(gitread, "_read_blobs", counted)
    return got


def test_map_imports_is_json_of_the_files_with_external_imports(repo, capsys):
    assert cli.main(["map", "--imports", "--repo", str(repo)]) == 0
    obj = json.loads(capsys.readouterr().out)
    assert obj["schema"] == "rco.externals/1"
    assert obj["files"] == WANT


def test_map_imports_for_files_is_compact_markdown(repo, capsys):
    assert cli.main(["map", "--imports", "--for", "pkg/core.py", "web/app.ts", "web/nope.ts", "--repo", str(repo)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("# rco map --imports  (SHA=") and out[0].endswith("files=2)")
    assert "pkg/core.py: jwt, os" in out and "web/app.ts: express" in out
    assert "note: no such code file: web/nope.ts" in out
    assert not any(line.startswith("pkg/use.py") for line in out)


def test_the_default_map_does_not_carry_the_imports(repo, capsys):
    assert cli.main(["map", "--repo", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "jwt" not in out and "express" not in out


def test_each_blob_is_read_once_and_a_warm_store_reads_none(repo, reads, capsys):
    assert cli.main(["map", "--imports", "--repo", str(repo)]) == 0
    cold = capsys.readouterr().out
    assert reads, "the cold run read nothing; the test proves nothing"
    twice = {b: n for b, n in collections.Counter(reads).items() if n > 1}
    assert not twice, twice
    reads.clear()
    assert cli.main(["map", "--imports", "--repo", str(repo)]) == 0
    assert capsys.readouterr().out == cold
    assert not reads, f"the warm run read {len(reads)} blob(s) the store holds"


def test_a_changed_file_is_the_only_one_read_again(repo, reads, capsys):
    assert cli.main(["map", "--imports", "--repo", str(repo)]) == 0
    capsys.readouterr()
    fixture.commit(repo, {"pkg/use.py": "import redis\nimport bcrypt\n"})
    reads.clear()
    assert cli.main(["map", "--imports", "--repo", str(repo)]) == 0
    assert json.loads(capsys.readouterr().out)["files"]["pkg/use.py"] == ["bcrypt", "redis"]
    assert len(reads) <= 2, reads


def test_the_edge_rule_and_the_external_rule_share_one_pass_over_a_file():
    srcs = {p: v.encode() for p, v in FILES.items()}
    f = repo_facts(frozenset(srcs), srcs)
    with memo.scope():
        assert file_edges("main.go", srcs["main.go"], f) == ("util/u.go",)
        assert file_externals("main.go", srcs["main.go"], f) == ("net/http",)
        assert memo.count("scan") == 1
    with memo.scope():
        assert file_edges("pkg/core.py", srcs["pkg/core.py"], f) == ("pkg/use.py",)
        assert file_externals("pkg/core.py", srcs["pkg/core.py"], f) == ("jwt", "os")
        assert memo.count("import_refs") == 1


def test_a_language_without_a_rule_has_no_externals():
    srcs = {"a.tf": b'module "m" {\n  source = "./m"\n}\n', "README.md": b"# x\n"}
    f = repo_facts(frozenset(srcs), srcs)
    assert file_externals("a.tf", srcs["a.tf"], f) == () and file_externals("README.md", b"x", f) == ()
