"""Function-level test selection: the pytest node IDs a change can reach (card 1410).

`rco tests` first picks test files through the import graph (rco.ci.affected).
This module narrows each selected Python test file to its test functions:

1. Changed symbols. Each changed `.py` file is parsed at BASE and HEAD and
   cut into units: a function, a method, a class's own body, an import alias,
   a module-level assignment. A unit whose AST differs (or that exists on one
   side only) is changed, and the names it binds are the changed symbols.
   Line moves and comments change nothing. Module-level code that is none of
   these (a call, a loop, an `if` other than `if __name__ == "__main__"`) cannot be
   cut into names, so its file is opaque.
2. Reach. Every unit in the files the import graph selected names what it
   uses: names, attributes, argument names (fixtures), import aliases, and
   identifier-shaped strings (`monkeypatch.setattr(m, "fn")`). A unit that
   uses a tainted name taints the names it binds, until nothing changes. The
   match is by name, not by type, so it can select too much, never too little
   for code that names what it calls. A method is matched only as an attribute
   (`x.run`, not a bare `run`), and it taints its class only when something
   that does not name it runs it: a dunder, or a base from outside the repo
   (`argparse`, `ast`). An import uses the names it takes, not its module path.
   A dropped in-repo import reaches past its file only through an importer
   that takes the name from it. A deleted or renamed test file seeds nothing:
   no code imports a test.
3. Tests. pytest's default collection: `test*` functions, `test*` methods of
   `Test*` classes (or of any class whose bases name `TestCase`). A test whose
   own uses (body, decorators, fixtures by argument name) hit a tainted name is
   selected as `path::test_fn` or `path::Class::test_fn`. A tainted non-test
   member of a test class (setup, a class attribute, a fixture method) selects
   the class as `path::Class`.

A file read by path (`ci/run.sh`, `tools/words.txt`, `docs/setup.md`) is a
changed symbol in each Python reader: the units whose text names it bind
changed names, so only the tests that reach those units run. So is a file
in a directory a unit walks or globs (`SRC.rglob("*.py")`, see tree_scans):
the units that walk it are changed.

A test file falls back to the whole file when the name match cannot see the
change: it reaches through the import graph an opaque change (a changed
non-Python code file nobody reads by path, a changed conftest.py, a file that
does not parse, unresolvable module-level code) or a reader that names a
changed file in module-level code or is not Python (a name in a comment or
the module docstring is not a read); a changed or
tainted autouse fixture, `pytest_` hook or module `pytestmark` is in its scope
(its own file or an ancestor conftest.py; a plain fixture is matched by the
argument name that asks for it);
it imports by a computed name (`importlib`, `__import__`); it uses
`indirect=` parametrize; it is not Python. Test config and infra
(pyproject.toml, pytest.ini, a top-level conftest.py, ...) already make the
answer run-all upstream, and every test file is then listed whole.
"""
from __future__ import annotations

from rco.ci.nodes.facts import (
    TestUsesReader,
    _FIXTURE_DIRS,
    _PATHISH,
    _WORD,
    _bounded,
    _code_uses,
    _import_path,
    _key_rx,
    _name_sets,
    _names_file,
    _test_class,
    file_facts,
    file_facts_in,
    key_hits,
    pick_from_facts,
)
from rco.ci.nodes.model import (
    Module,
    Unit,
    _DYNAMIC,
    _IDENT,
    _INDIRECT,
    _NAMING_CALLS,
    _REPORT_HOOKS,
    _SCAN_HINT,
    _WRAPPERS,
    _chain,
    _is_fixture,
    _main_guard,
    _reach,
    _requests,
    _targets,
    _uses,
    _uses_in,
)
from rco.ci.nodes.parser import (
    ParseReader,
    _NoProse,
    _PARSE_VERSION,
    _STRUCTURAL,
    _add,
    _blob_parse_parts,
    _docstrings,
    _entries,
    _hosted,
    _implicit,
    _module_aliases,
    _outside,
    _parse,
    _parse_cached,
    _parse_from,
    _parse_obj,
    _path_keys,
    _qualify,
    _same_nodes,
    _statements,
    _strings,
    _unit_from,
    _unit_obj,
    code_text,
    parse,
    parse_in,
    prefetch_parse,
)
from rco.ci.nodes.scans import (
    Scan,
    TreeReader,
    _GLOB_FUNCS,
    _SCAN_ATTRS,
    _SCAN_FUNCS,
    _cut,
    _env,
    _fname,
    _join,
    _modules,
    _repo_path,
    _scans_in,
    _split_glob,
    _up,
    reads_repo,
    scanned,
    tree_scans,
    tree_scans_in,
)
from rco.ci.nodes.select import (
    Nodes,
    _LANG_TESTS,
    _ancestor_conftests,
    _closure,
    _root,
    select_nodes,
)
from rco.ci.nodes.reach import (
    Change,
    _BUILTIN_METHODS,
    _asks,
    _collected_only,
    _dotted,
    _imported,
    _own,
    _private_class,
    _qualified,
    _qualified_names,
    _reach_direct,
    _regrow,
    _takes,
    _unit_reach,
    _units,
    attribute_names,
    change,
    fixture_names,
    keyed_taint,
    polymorphic,
    seed_names,
    taint,
)

__all__ = [
    "Change",
    "Module",
    "Nodes",
    "ParseReader",
    "Scan",
    "TestUsesReader",
    "TreeReader",
    "Unit",
    "attribute_names",
    "change",
    "code_text",
    "file_facts",
    "file_facts_in",
    "fixture_names",
    "key_hits",
    "keyed_taint",
    "parse",
    "parse_in",
    "pick_from_facts",
    "polymorphic",
    "prefetch_parse",
    "reads_repo",
    "scanned",
    "seed_names",
    "select_nodes",
    "taint",
    "tree_scans",
    "tree_scans_in",
]
