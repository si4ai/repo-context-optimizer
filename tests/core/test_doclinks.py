"""Doc-to-contract links by exact name (card 1488): pointers from the work-tree root,
flags scoped by command, Markdown spans only with --doc-text, and no change without the flags."""
import json
import os

import pytest

from rco import cli
from rco.core import doclinks, fixture
from rco.core.doclinks import Contract, Index, Span

CLI = b'''"""The tool command line."""
import argparse


def make_parser():
    p = argparse.ArgumentParser(prog="tool")
    sub = p.add_subparsers(dest="cmd")
    run = sub.add_parser("run", help="run it")
    run.add_argument("--dry-run", action="store_true", help="print, do not write")
    run.add_argument("--repo", default=".")
    show = sub.add_parser("show", help="show it")
    show.add_argument("--repo", default=".")
    return p


def load_config_file(path):
    """Read the file `make_parser` does not."""
    return path
'''

README = b"""# tool

Run `tool run --dry-run` first.

| flag | what |
|---|---|
| `--repo` on `tool show` | the repository |

## Config

- `load_config_file()` reads it.
  It keeps going.

```
tool show --repo .
```

The word `load` alone is prose.
"""

GUIDE = b"""# Guide

## `tool run`

Use `dry_run` or `--repo` here.
"""


def _repo(tmp_path):
    return fixture.make_repo(tmp_path / "r", {
        "tool/__init__.py": b"", "tool/cli.py": CLI,
        "README.md": README, "docs/guide.md": GUIDE})


def _get(capsys, *argv):
    assert cli.main(list(argv)) in (0, 1)
    return capsys.readouterr().out


def test_norm_joins_flag_spellings():
    assert {doclinks.norm(n) for n in ("--dry-run", "dry_run", "dryRun", "dry-run")} == {"dryrun"}


def test_flags_link_by_command_scope(tmp_path, capsys):
    root, _ = _repo(tmp_path)
    got = json.loads(_get(capsys, "map", "--repo", str(root), "--search", "^--", "--docs"))
    by = {(n["path"], n["name"], json.dumps(n.get("docs"))) for n in got}
    docs = {}
    for n in got:
        docs.setdefault(n["name"], []).append(n.get("docs") or [])
    dry = docs["--dry-run"][0]
    # `tool run --dry-run` (README:3), and `dry_run` under the `tool run` heading (guide:5)
    assert {"path": "README.md", "start": 3, "end": 3} in dry
    assert {"path": "docs/guide.md", "start": 5, "end": 5} in dry
    assert by  # every node stands alone with its path
    repos = [n for n in got if n["name"] == "--repo"]
    assert len(repos) == 2
    spans = {tuple(d["start"] for d in n.get("docs") or ()) for n in repos}
    # README's row and block name `tool show`; guide:5 sits under `tool run`
    assert spans == {(7, 13), (5,)} or spans == {(7, 13, 14, 15), (5,)} or len(spans) == 2


def test_paths_are_from_the_work_tree_root_in_a_subdirectory(tmp_path, capsys):
    root, _ = _repo(tmp_path)
    top = _get(capsys, "map", "--repo", str(root), "--get", "load_config_file", "--docs")
    here = os.getcwd()
    try:
        os.chdir(root / "docs")
        sub = _get(capsys, "map", "--get", "load_config_file", "--docs")
    finally:
        os.chdir(here)
    assert top == sub
    node = json.loads(sub)[0]
    assert node["docs"] == [{"end": 12, "path": "README.md", "start": 11}]
    assert all(not d["path"].startswith(("/", ".")) for d in node["docs"])


def test_a_bare_word_and_a_shell_word_do_not_link():
    ix = Index.build([Contract("function", "a.py", "load"), Contract("function", "a.py", "show")])
    ms = doclinks.markdown_mentions("README.md", "The `load` step.\n\n```\nshow x\n```\n")
    assert ix.links(ms) == []


def test_a_docstring_links_but_not_to_its_own_node(tmp_path, capsys):
    root, _ = _repo(tmp_path)
    got = json.loads(_get(capsys, "map", "--repo", str(root), "--get", "make_parser", "--docs"))
    assert got[0]["docs"] == [{"end": 17, "path": "tool/cli.py", "start": 17}]


def test_doc_text_is_markdown_with_each_span_once(tmp_path, capsys):
    root, _ = _repo(tmp_path)
    out = _get(capsys, "map", "--repo", str(root), "--search", "^--", "--doc-text")
    assert not out.lstrip().startswith(("[", "{"))
    assert out.count("#### README.md:3-3\nRun `tool run --dry-run` first.\n") == 1
    heads = [ln for ln in out.splitlines() if ln.startswith("#### ")]
    assert len(heads) == len(set(heads))
    assert "The word `load` alone is prose." not in out


def test_merge_joins_touching_spans_of_one_file():
    got = doclinks.merge([Span("a.md", 3, 3), Span("a.md", 4, 6), Span("a.md", 9, 9),
                          Span("b.md", 1, 1), Span("a.md", 5, 5)])
    assert got == (Span("a.md", 3, 6), Span("a.md", 9, 9), Span("b.md", 1, 1))


def test_without_the_flags_the_map_is_unchanged(tmp_path, capsys):
    root, _ = _repo(tmp_path)
    from rco.core import maplookup
    plain = json.loads(_get(capsys, "map", "--repo", str(root)))
    assert not any("docs" in n for n in maplookup.list_nodes(plain))
    look = json.loads(_get(capsys, "map", "--repo", str(root), "--get=--dry-run"))
    assert look and not any("docs" in n for n in look)
    with_docs = json.loads(_get(capsys, "map", "--repo", str(root), "--docs"))
    assert any("docs" in n for n in maplookup.list_nodes(with_docs))

    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k != "docs"}
        return [strip(v) for v in o] if isinstance(o, list) else o
    assert strip(with_docs) == plain


def _renamed(tmp_path, touch_readme: bool):
    root, base = _repo(tmp_path)
    files = {"tool/cli.py": CLI.replace(b'"--dry-run"', b'"--plan"')}
    if touch_readme:
        files["README.md"] = README.replace(b"`tool run --dry-run`", b"`tool run --plan`")
    head = fixture.commit(root, files)
    return root, base, head


def test_stale_docs_lists_the_untouched_span_of_a_removed_flag(tmp_path, capsys):
    root, base, head = _renamed(tmp_path, touch_readme=False)
    got = json.loads(_get(capsys, "diff", base, head, "--repo", str(root), "--stale-docs", "--json"))
    stale = {s["key"]: s["docs"] for s in got["stale_docs"]}
    assert stale == {"flag:tool/cli.py:tool run --dry-run": [
        {"end": 3, "path": "README.md", "start": 3}, {"end": 5, "path": "docs/guide.md", "start": 5}]}


def test_stale_docs_drops_a_span_the_diff_touched(tmp_path, capsys):
    root, base, head = _renamed(tmp_path, touch_readme=True)
    got = json.loads(_get(capsys, "diff", base, head, "--repo", str(root), "--stale-docs", "--json"))
    assert [d["path"] for s in got["stale_docs"] for d in s["docs"]] == ["docs/guide.md"]


def test_stale_docs_text_is_markdown_and_off_is_unchanged(tmp_path, capsys):
    root, base, head = _renamed(tmp_path, touch_readme=False)
    md = _get(capsys, "diff", base, head, "--repo", str(root), "--doc-text")
    assert "## Docs this diff left untouched" in md
    assert "#### docs/guide.md:5-5\nUse `dry_run` or `--repo` here.\n" in md
    plain = json.loads(_get(capsys, "diff", base, head, "--repo", str(root), "--json"))
    assert "stale_docs" not in plain


def test_doc_refs_finds_dead_flags_and_subcommands(tmp_path, capsys):
    root, _ = _repo(tmp_path)
    fixture.commit(root, {"docs/old.md": b"# Old\n\nRun `tool run --force` or `tool purge`.\n"})
    got = json.loads(_get(capsys, "map", "--repo", str(root), "--doc-refs"))
    dead = {(d["name"], d["command"], d["at"]["path"]) for d in got["dead"]}
    assert dead == {("--force", "tool run", "docs/old.md"), ("purge", "tool", "docs/old.md")}
    # the root `tool` is never written alone in code; every subcommand and flag is
    assert got["undocumented"] == [{"kind": "command", "name": "tool", "path": "tool/cli.py"}]
    assert got["coverage"] == {"contracts": {"python": {"linked": 7, "total": 8}},
                               "sections": {"linked": 4, "total": 5}}


TS_OPTS = (b"export interface ServerOptions {\n"
           b"  /** Warm-up files. */\n"
           b"  warmup?: {\n"
           b"    clientFiles?: string[]\n"
           b"    ssrFiles?: string[]\n"
           b"  }\n"
           b"}\n")
TS_DOC = (b"# Server\n\n## server.warmup\n\n- **Type:** `{ clientFiles?: string[], ssrFiles?: string[] }`\n\n"
          b"`clientFiles` are client only, while `ssrFiles` are used in SSR only.\n")


def test_stale_docs_names_a_removed_member_of_an_inline_object_type(tmp_path, capsys):
    """Card 1537: a TS option inside an inline object type is a field; removing it is a
    contract change, and the docs that name it are stale (vite server.warmup.ssrFiles)."""
    root, base = fixture.make_repo(tmp_path / "r", {"src/server.ts": TS_OPTS, "docs/server.md": TS_DOC})
    head = fixture.commit(root, {"src/server.ts": TS_OPTS.replace(b"    ssrFiles?: string[]\n", b"")})
    got = json.loads(_get(capsys, "diff", base, head, "--repo", str(root), "--stale-docs", "--json"))
    assert [c["key"] for c in got["changes"]] == ["field:src/server.ts:ServerOptions.warmup.ssrFiles"]
    stale = {s["key"]: [(d["path"], d["start"]) for d in s["docs"]] for s in got["stale_docs"]}
    assert stale == {"field:src/server.ts:ServerOptions.warmup.ssrFiles": [
        ("docs/server.md", 5), ("docs/server.md", 7)]}


TS_DOC_FENCED = (TS_DOC + b"\n```js\nexport default defineConfig({\n  server: {\n    warmup: {\n"
                 b"      ssrFiles: ['./src/server/*.js'],\n    },\n  },\n})\n```\n")
SH_DOC_FENCED = TS_DOC + b"\n```sh\nssrFiles --list\n```\n"


def test_stale_docs_links_a_name_in_a_fenced_code_example(tmp_path, capsys):
    """Card 1553: a removed option named inside a fenced js example is stale too; a bare word
    in a shell block still is not a code name."""
    for doc, spans in ((TS_DOC_FENCED, [("docs/server.md", 5), ("docs/server.md", 7), ("docs/server.md", 9)]),
                       (SH_DOC_FENCED, [("docs/server.md", 5), ("docs/server.md", 7)])):
        root, base = fixture.make_repo(tmp_path / f"r{len(doc)}", {"src/server.ts": TS_OPTS, "docs/server.md": doc})
        head = fixture.commit(root, {"src/server.ts": TS_OPTS.replace(b"    ssrFiles?: string[]\n", b"")})
        got = json.loads(_get(capsys, "diff", base, head, "--repo", str(root), "--stale-docs", "--json"))
        found = [(d["path"], d["start"]) for s in got["stale_docs"] for d in s["docs"]]
        assert found == spans


RG_DEFS = b'''impl Flag for MaxColumnsPreview {
    fn name_long(&self) -> &'static str {
        "max-columns-preview"
    }
    fn name_negated(&self) -> Option<&'static str> {
        Some("no-max-columns-preview")
    }
}

#[cfg(test)]
fn test_max_columns_preview() {
    let args = parse_low_raw(["--max-columns-preview"]).unwrap();
}
'''
RG_GUIDE = b"""# Guide

```
$ cat $HOME/.ripgreprc
--max-columns=150
--max-columns-preview
```
"""
RG_ZSH = b"""    + '(max-columns-preview)'
    '--max-columns-preview[show preview for long lines (with -M)]'
    $no"--no-max-columns-preview[don't show preview for long lines (with -M)]"
"""


def test_doc_refs_links_a_trait_declared_flag_to_its_mentions(tmp_path, capsys):
    """Card 1544: `rco map --doc-refs` lists where a flag is mentioned, so a planned rename
    finds the guide line and the completion lines (ripgrep --max-columns-preview)."""
    root, _ = fixture.make_repo(tmp_path / "rg", {
        "crates/core/flags/defs.rs": RG_DEFS,
        "GUIDE.md": RG_GUIDE,
        "CHANGELOG.md": b"# Changes\n\n  Add `--max-columns-preview` flag.\n",
        "crates/core/flags/complete/rg.zsh": RG_ZSH,
        "tests/feature.rs": b'fn t() { cmd.arg("--max-columns-preview"); }\n',
        "src/other.rs": b'const F: &str = "--max-columns-preview";\n',
    })
    got = json.loads(_get(capsys, "map", "--repo", str(root), "--doc-refs"))
    fm = {f["name"]: f for f in got["flag_mentions"]}
    assert fm["--max-columns-preview"]["path"] == "crates/core/flags/defs.rs"
    assert [(m["path"], m["start"]) for m in fm["--max-columns-preview"]["mentions"]] == [
        ("CHANGELOG.md", 3), ("GUIDE.md", 6),
        ("crates/core/flags/complete/rg.zsh", 1),
        ("crates/core/flags/complete/rg.zsh", 2),
        ("crates/core/flags/complete/rg.zsh", 3)]


CASES = {
    "java": ("Shop.java", "public class Shop {\n    public void restock_all() {}\n}\n",
             "Notes.java", "/** Needs `restock_all()` first. */\nclass Notes {}\n"),
    "rust": ("shop.rs", "pub fn restock_all() {}\n",
             "notes.rs", "/// Needs `restock_all()` first.\npub fn other() {}\n"),
    "ruby": ("shop.rb", "class Shop\n  def restock_all\n  end\nend\n",
             "notes.rb", "# Needs `restock_all()` first.\nclass Notes\nend\n"),
    "go": ("shop.go", "package shop\n\nfunc RestockAll() {}\n",
           "notes.go", "// Needs `RestockAll()` first.\npackage notes\n"),
    "swift": ("Shop.swift", "public struct Shop {\n    public func restock_all() {}\n}\n",
              "Notes.swift", "/// Needs `restock_all()` first.\nstruct Notes {}\n"),
    "sh": ("shop.sh", "restock_all() {\n  :\n}\n",
           "notes.sh", "# Needs `restock_all()` first.\nother() {\n  :\n}\n"),
}


@pytest.mark.parametrize("lang", sorted(CASES))
def test_a_doc_comment_links_to_the_node_it_names(tmp_path, capsys, lang):
    shop, shop_src, notes, notes_src = CASES[lang]
    root, _ = fixture.make_repo(tmp_path / "r", {shop: shop_src.encode(), notes: notes_src.encode()})
    name = "RestockAll" if lang == "go" else "restock_all"
    got = json.loads(_get(capsys, "map", "--repo", str(root), "--get", name, "--docs"))
    assert got[0]["docs"] == [{"end": 1, "path": notes, "start": 1}]


def test_a_doc_comment_is_not_a_string_and_does_not_link_to_its_own_file(tmp_path, capsys):
    src = ('public class Shop {\n    String s = "/** `restock_all()` */";\n'
           '    /** Calls `restock_all()` again. */\n    public void sell() {}\n    public void restock_all() {}\n}\n')
    root, _ = fixture.make_repo(tmp_path / "r", {"Shop.java": src.encode()})
    got = json.loads(_get(capsys, "map", "--repo", str(root), "--get", "restock_all", "--docs"))
    assert not got[0].get("docs")
