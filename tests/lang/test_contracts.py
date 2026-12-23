"""Contract parity (card 1459): each language's fixture shows what rco.lang.contracts says it owes.

One fixture repo, tests/fixtures/contracts, holds one directory per language.
A `required` item must show in that directory, a `planned` or `n/a` item must
not (move a planned cell to required when rco starts to emit it), and
`optional` is not checked.
"""
from collections import defaultdict
from fnmatch import fnmatch
from pathlib import Path

import pytest

from rco.ci.affected import affected, is_code, is_test
from rco.core import build, fixture, imports
from rco.core.forest import build_forest
from rco.core.forest_model import forest_to_obj
from rco.core.model import Kind, walk
from rco.lang.contracts import CONTRACTS, ITEMS, SHAPE_ITEMS, SHAPES, STATUSES, cells
from rco.registry import LANGUAGES

ROOT = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "contracts"
CONTAINERS = {Kind.FILE.value, Kind.PYMODULE.value, Kind.SRCMODULE.value}
# kept out of the fixture directory so the repo's own pytest does not collect it
PY_TEST = ("python/tests/test_store.py",
           b"from python.tool.store import open_store\n\n\ndef test_get():\n    assert open_store().get('k') == 'k'\n")
CHANGED = "python/tool/store.py"


def _files() -> dict[str, bytes]:
    files = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in sorted(ROOT.rglob("*")) if p.is_file()}
    files[PY_TEST[0]] = PY_TEST[1]
    return files


def _plain_source(path: str) -> bool:
    """A code file that is neither a test nor a build file: touching it never runs every test."""
    name = path.rsplit("/", 1)[-1]
    build_names = {g for lang in LANGUAGES for g in (lang.build_files or ())}
    return is_code(path) and not is_test(path) and not any(fnmatch(name, g) for g in build_names)


def _shapes(lang: str, n) -> set[str]:
    """The shape items one class node shows, by the spellings SHAPES lists for its language."""
    attrs = dict(n.attrs)
    out = set()
    for shape, (_status, words) in SHAPES.get(lang, {}).items():
        if shape == "enum_members":
            continue
        hit = any(attrs.get(w[5:]) == "1" if w.startswith("attr:") else attrs.get("kind") == w for w in words)
        if hit:
            out.add(f"shape.{shape}")
            if shape == "enum" and n.children:
                out.add("shape.enum_members")
    return out


def _lang(path: str) -> str:
    return path.split("/", 1)[0]


@pytest.fixture(scope="module")
def facts(tmp_path_factory) -> dict[str, set[str]]:
    """language -> the items its fixture directory shows."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("RCO_FACTS_DB", str(tmp_path_factory.mktemp("facts") / "facts.db"))
        mp.setenv("RCO_WORKERS", "1")
        files = _files()
        repo, sha = fixture.make_repo(tmp_path_factory.mktemp("contracts") / "r", files)
        out: dict[str, set[str]] = defaultdict(set)
        for tree in build.build_map(repo, sha).trees:
            for key, n in walk(tree):
                lang = _lang(key.split(":", 2)[1])
                if n.kind.value not in CONTAINERS:
                    out[lang].add(n.kind.value)
                if n.kind is Kind.CLASS:
                    out[lang] |= _shapes(lang, n)
                out[lang] |= {f for f, v in (("sig", n.sig), ("doc", n.doc), ("lines", n.line_begin)) if v}
                if dict(n.attrs).get("vis"):
                    out[lang].add("vis")
                if dict(n.attrs).get("decorators"):
                    out[lang].add("decorators")
        for path, targets in imports.file_graph(sorted(files), files).items():
            if targets:
                out[_lang(path)].add("edges")
        for path, names in imports.file_externals(sorted(files), files).items():
            if names:
                out[_lang(path)].add("externals")
        for mod in forest_to_obj(build_forest(repo, sha))["modules"]:
            if mod.get("entry_points"):
                out[_lang(mod["id"])].add("entry_points")
            for k, v in mod.get("owns", {}).items():
                if v:
                    out[_lang(mod["id"])].add(f"owns.{k}")
        change = {CHANGED: files[CHANGED].replace(b"def open_store()", b"def open_store(n: int = 0)")}
        tested = {_lang(p) for p in files if is_test(p)}  # proto and graphql changes would run every test
        change |= {p: b + b"\n" for p, b in files.items()
                   if p != CHANGED and _lang(p) in tested and _plain_source(p)}
        go = "go/lib/lib.go"
        if go in files:
            src = change.get(go, files[go])
            change[go] = src.replace(b"return &Store{}", b"return &Store{Name: \"x\"}")
        js = "js/store.ts"
        if js in files:
            src = change.get(js, files[js])
            change[js] = src.replace(b"return new Store();", b"const s = new Store(); return s;")
        java = "java/app/Store.java"
        if java in files:
            src = change.get(java, files[java])
            change[java] = src.replace(b"return key;", b"return key + \"\";")
        rust = "rust/src/store.rs"
        if rust in files:
            src = change.get(rust, files[rust])
            change[rust] = src.replace(b"String::new()", b"String::from(\"\")")
        edits = {  # one function body per language, named by the language's fixture test
            "kotlin/Store.kt": (b"fun get(key: String): String = key", b"fun get(key: String): String = key + \"\""),
            "csharp/Store.cs": (b"public string Get(string key) => key;", b"public string Get(string key) => key + \"\";"),
            "swift/Sources/App/Store.swift": (b"-> String { key }", b"-> String { key + \"\" }"),
            "php/Store.php": (b"return $key;", b"return $key . '';"),
            "ruby/store.rb": (b"    key\n  end", b"    key.to_s\n  end"),
            "c/main.c": (b"return a + b;", b"return b + a;"),
        }
        for path, (old, new) in edits.items():
            if path in files:
                change[path] = change.get(path, files[path]).replace(old, new)
        head = fixture.commit(repo, change)
        for node in affected(repo, sha, head).nodes:
            if "::" in node:
                out[_lang(node)].add("test_functions")
        return dict(out)


CHECKED = set(ITEMS) - {"deps"}  # deps is not modeled: nothing shows it yet


def test_every_language_gives_every_item_one_status():
    for lang, by_status in CONTRACTS.items():
        assert set(by_status) <= set(STATUSES), lang
        listed = [i for items in by_status.values() for i in items.split()]
        assert sorted(listed) == sorted(i for i in ITEMS if i not in SHAPE_ITEMS), lang
        assert set(cells(lang)) == set(ITEMS), lang


def test_every_shape_cell_names_its_spelling():
    for lang, shapes in SHAPES.items():
        assert lang in CONTRACTS, lang
        for shape, (status, words) in shapes.items():
            assert f"shape.{shape}" in ITEMS and status in STATUSES and words, (lang, shape)
        assert ("enum" in shapes) == ("enum_members" in shapes), lang


def test_every_language_with_an_extractor_has_a_row_and_a_fixture():
    langs = {lang.name for lang in LANGUAGES} | {"sql"}
    assert set(CONTRACTS) == langs
    assert {p.name for p in ROOT.iterdir() if p.is_dir()} == langs


def test_an_unchecked_item_is_never_required():
    for lang in CONTRACTS:
        for item in set(ITEMS) - CHECKED:
            assert cells(lang)[item] in ("planned", "n/a"), (lang, item)


@pytest.mark.parametrize("lang", sorted(CONTRACTS))
def test_the_fixture_shows_what_the_table_says(lang, facts):
    shown = facts.get(lang, set())
    c = cells(lang)
    missing = sorted(i for i in CHECKED if c[i] == "required" and i not in shown)
    assert not missing, f"{lang}: required but not emitted: {missing}"
    early = sorted(i for i in CHECKED if c[i] == "planned" and i in shown)
    assert not early, f"{lang}: planned but now emitted, move to required: {early}"
    wrong = sorted(i for i in CHECKED if c[i] == "n/a" and i in shown)
    assert not wrong, f"{lang}: n/a but emitted: {wrong}"
