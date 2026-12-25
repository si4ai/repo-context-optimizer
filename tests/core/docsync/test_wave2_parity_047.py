"""Wave 2: doc-sync namespace refs, polyglot class names, re-export aliases, doc comments."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from rco import cli
from rco.core import fixture
from rco.registry import doc_comment_blocks, is_doc_comment_path

B = chr(96)


def _docsync(root: Path, capsys) -> dict:
    cli.main(["map", "--repo", str(root), "--doc-sync", "--format", "json"])
    return json.loads(capsys.readouterr().out)


def _dead(data: dict) -> set[tuple[str, str]]:
    return {(d["name"], d["owner"]) for d in data["docs_to_code"]["symbols"]}


def _q(s: str) -> str:
    return B + s + B


def test_namespace_qualified_refs_resolve_for_csharp_java_php(tmp_path: Path, capsys):
    root, _ = fixture.make_repo(tmp_path / "ns", {
        "dotnet/Engine.cs": "namespace Acme.Core;\npublic class Engine { public void Start() {} }\n",
        "jvm/src/main/java/org/example/Engine.java": (
            "package org.example;\npublic class Engine { public void run() {} }\n"),
        "php/Engine.php": "<?php\nnamespace Acme\\Lib;\nclass Engine { public function boot() {} }\n",
        "docs/guide.md": (
            "# Guide\n\n"
            + ", ".join(_q(x) for x in (
                "Acme.Core.Engine", "Acme.Core.Missing", "Acme.Core.Engine.Start()",
                "Acme.Core.Engine.gone_member()", "org.example.Engine", "org.example.Gone",
                "org.example.Engine.run()", "org.example.Engine.nope()",
                "Acme\\Lib\\Engine", "Acme\\Lib\\Missing", "Acme\\Lib\\Engine::boot",
                "Acme\\Lib\\Engine::nope")) + ".\n"),
    })
    dead = _dead(_docsync(root, capsys))
    assert ("Acme.Core.Missing", "Acme.Core") in dead
    assert ("Acme.Core.Engine.gone_member()", "Acme.Core.Engine") in dead
    assert ("org.example.Gone", "org.example") in dead
    assert ("org.example.Engine.nope()", "org.example.Engine") in dead
    assert ("Acme\\Lib\\Missing", "Acme.Lib") in dead
    assert ("Acme\\Lib\\Engine::nope", "Acme.Lib.Engine") in dead
    live = {n for n, _ in dead}
    for ok in ("Acme.Core.Engine", "Acme.Core.Engine.Start()", "org.example.Engine",
               "org.example.Engine.run()", "Acme\\Lib\\Engine", "Acme\\Lib\\Engine::boot"):
        assert ok not in live, (ok, dead)


def test_namespace_declared_only_in_fixtures_does_not_flag_doc_prose(tmp_path: Path, capsys):
    root, _ = fixture.make_repo(tmp_path / "fxns", {
        "tests/fixtures/contracts/java/app/Store.java": (
            "package app;\npublic class Store { public String get(String k) { return k; } }\n"),
        "tests/fixtures/contracts/kotlin/App.kt": "package app\n\nclass App\n",
        "docs/guide.md": (
            "# Guide\n\n"
            + ", ".join(_q(x) for x in ("app.route", "app.VERB(path)", "app.get")) + ".\n"),
    })
    dead = _dead(_docsync(root, capsys))
    assert not {n for n, o in dead if o == "app" or o.startswith("app.")}, dead


def test_namespace_declared_in_production_still_flags_dead_refs(tmp_path: Path, capsys):
    root, _ = fixture.make_repo(tmp_path / "prodns", {
        "tests/fixtures/contracts/java/app/Store.java": (
            "package app;\npublic class Store { public String get(String k) { return k; } }\n"),
        "src/main/java/app/Routes.java": (
            "package app;\npublic class Routes { public void show() {} }\n"),
        "docs/guide.md": "# Guide\n\n" + _q("app.Routes") + " and " + _q("app.Missing") + ".\n",
    })
    dead = _dead(_docsync(root, capsys))
    assert ("app.Missing", "app") in dead, dead
    assert "app.Routes" not in {n for n, _ in dead}, dead


def test_go_package_clause_that_differs_from_its_directory(tmp_path: Path, capsys):
    root, _ = fixture.make_repo(tmp_path / "go", {
        "go.mod": "module example.com/shop\n\ngo 1.22\n",
        "internal/store/memory.go": "package memorystore\nfunc Open() *Store { return &Store{} }\ntype Store struct{}\n",
        "docs/guide.md": "# Guide\n\n" + _q("memorystore.Open()") + " and " + _q("memorystore.Missing()") + ".\n",
    })
    dead = _dead(_docsync(root, capsys))
    assert ("memorystore.Missing()", "memorystore") in dead
    assert "memorystore.Open()" not in {n for n, _ in dead}


def test_polyglot_same_class_name_does_not_flag_a_live_ruby_member(tmp_path: Path, capsys):
    root, _ = fixture.make_repo(tmp_path / "poly", {
        "cs/Widget.cs": "namespace Acme.Core;\npublic class Widget {}\n",
        "lib/widget.rb": "module Acme\n  class Widget\n    def spin; end\n  end\nend\n",
        "docs/guide.md": "# Guide\n\n" + _q("Acme::Widget#spin") + " and " + _q("Acme::Widget#nope") + ".\n",
    })
    dead = _dead(_docsync(root, capsys))
    assert "Acme::Widget#spin" not in {n for n, _ in dead}, dead
    assert ("Acme::Widget#nope", "Acme::Widget") in dead


def test_go_reexport_alias_is_not_an_unlinked_module(tmp_path: Path, capsys):
    root, _ = fixture.make_repo(tmp_path / "alias", {
        "go.mod": "module example.com/demo\n\ngo 1.22\n",
        "api/api.go": "package api\n\nimport \"example.com/demo/sub\"\n\ntype Engine = sub.Engine\n",
        "sub/engine.go": "package sub\ntype Engine struct{}\n",
        "docs/guide.md": "# Guide\n\nOverview.\n",
    })
    data = _docsync(root, capsys)
    unlinked = {m["module"] if isinstance(m, dict) else m for m in data["code_to_docs"]["trees"]["unlinked_modules"]}
    assert "api" not in unlinked, unlinked
    assert "sub" in unlinked, unlinked


def test_alias_with_no_target_is_still_counted(tmp_path: Path, capsys):
    root, _ = fixture.make_repo(tmp_path / "alias2", {
        "go.mod": "module example.com/demo\n\ngo 1.22\n",
        "api/api.go": "package api\n\ntype LocalName = MissingTarget\n",
        "docs/guide.md": "# Guide\n\nOverview.\n",
    })
    data = _docsync(root, capsys)
    unlinked = {m["module"] if isinstance(m, dict) else m for m in data["code_to_docs"]["trees"]["unlinked_modules"]}
    assert "api" in unlinked, unlinked


def test_barrel_files_in_php_ruby_csharp_java_add_no_export_noise(tmp_path: Path, capsys):
    root, _ = fixture.make_repo(tmp_path / "barrels", {
        "php/autoload_all.php": "<?php\nrequire_once __DIR__ . '/src/Engine.php';\n",
        "php/src/Engine.php": "<?php\nnamespace App;\nclass Engine {}\n",
        "lib/demo.rb": "require_relative 'demo/engine'\n",
        "lib/demo/engine.rb": "class Engine\nend\n",
        "cs/usings.cs": "global using Lib.Internal;\n",
        "cs/Internal/Engine.cs": "namespace Lib.Internal;\npublic class Engine {}\n",
        "src/com/acme/Engine.java": "package com.acme;\npublic class Engine {}\n",
        "docs/guide.md": "# Guide\n\nUse " + _q("Engine") + ".\n",
    })
    data = _docsync(root, capsys)
    assert data["code_to_docs"]["trees"]["exports"] == []


DOC_CASES = [
    ("pkg/api.pyi", f'"""Uses {B}fetch_item{B}."""\ndef fetch_item() -> int: ...\n', "fetch_item"),
    ("types/api.d.ts", f"/** Uses {B}fetchItem{B}. */\nexport declare function fetchItem(): string;\n", "fetchItem"),
    ("svc.proto", f"// Uses {B}OrderReq{B}.\nmessage OrderReq {{}}\n", "OrderReq"),
    ("schema.graphql", f'"Uses {B}Item{B}."\ntype Query {{ a: Int }}\n', "Item"),
    ("schema.graphql", f"# Uses {B}Item{B}.\ntype Item {{ id: ID }}\n", "Item"),
    ("Card.vue", f"<script>\n/** Uses {B}formatTitle{B}. */\nexport function formatTitle(t) {{ return t; }}\n</script>\n", "formatTitle"),
    ("Panel.svelte", f"<script>\n/** Uses {B}formatLabel{B}. */\nexport function formatLabel(t) {{ return t; }}\n</script>\n", "formatLabel"),
    ("Page.astro", f"---\n/** Uses {B}formatHeading{B}. */\nexport function formatHeading(t) {{ return t; }}\n---\n<div />\n", "formatHeading"),
]


@pytest.mark.parametrize("path,text,name", DOC_CASES)
def test_doc_comments_are_read_for_stubs_schemas_and_components(path, text, name):
    assert is_doc_comment_path(path)
    bodies = "\n".join(b for _, _, b in doc_comment_blocks(path, text))
    assert B + name + B in bodies, (path, bodies)


def test_a_pyi_docstring_links_to_the_node_it_names(tmp_path: Path, capsys):
    root, _ = fixture.make_repo(tmp_path / "pyi", {
        "pkg/shop.py": "def restock_all():\n    return 1\n",
        "pkg/notes.pyi": f'"""Needs {B}restock_all{B} first."""\n',
    })
    cli.main(["map", "--repo", str(root), "--get", "restock_all", "--docs"])
    got = json.loads(capsys.readouterr().out)
    assert {"end": 1, "path": "pkg/notes.pyi", "start": 1} in got[0]["docs"]
