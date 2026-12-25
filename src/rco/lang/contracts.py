"""The contracts each language owes, per language (card 1459). This table is the source of record.

An item is a node kind on a map Tree (micro), a node field (`sig`, `doc`,
`lines`) or a fact about the repo (macro: import edges, Forest entry points
and owns, external dependencies, test-function selection). Each language
gives every item one status:

- `required`: rco emits it today; the parity test (tests/lang/test_contracts.py)
  fails when the language's fixture under tests/fixtures/contracts stops
  showing it;
- `planned`: the language has this contract, but rco does not emit it yet;
  the parity test fails when the fixture starts showing it, so the cell is
  moved to `required` in the same change;
- `optional`: emitted for some code only (the fixture is not checked);
- `n/a`: the language has no such contract; the parity test fails when the
  fixture shows one.

Add an item only when a measured task needs it. The README "Contract parity"
table is generated from this file by tools/contracts_matrix.py.
"""
from __future__ import annotations

STATUSES = ("required", "planned", "optional", "n/a")

# item -> (micro or macro, what it means)
ITEMS: dict[str, tuple[str, str]] = {
    "class": ("micro", "a type: class, struct, interface, enum, alias (attrs.kind says which)"),
    "function": ("micro", "a top-level function"),
    "method": ("micro", "a function inside a type"),
    "field": ("micro", "a field or property of a type"),
    "constant": ("micro", "a named constant"),
    "export": ("micro", "an exported value"),
    "command": ("micro", "a command-line command"),
    "flag": ("micro", "a command-line flag or argument"),
    "route": ("micro", "an HTTP route"),
    "table": ("micro", "a database table"),
    "view": ("micro", "a database view"),
    "column": ("micro", "a table column"),
    "index": ("micro", "a table index"),
    "procedure": ("micro", "a stored procedure or COBOL paragraph"),
    "sig": ("micro", "signature text on a node"),
    "doc": ("micro", "the leading doc line on a node"),
    "lines": ("micro", "line_begin and line_end on a node"),
    "shape.struct": ("micro", "a record-like type with fields: struct, record, data class, message"),
    "shape.interface": ("micro", "an interface, protocol or trait"),
    "shape.enum": ("micro", "an enum type"),
    "shape.enum_members": ("micro", "the members of an enum, as children of it"),
    "shape.alias": ("micro", "a type alias"),
    "edges": ("macro", "import edges between files"),
    "entry_points": ("macro", "Forest entry points of a module"),
    "owns.commands": ("macro", "Forest: the commands a module owns"),
    "owns.routes": ("macro", "Forest: the HTTP routes a module owns"),
    "owns.tables": ("macro", "Forest: the tables and views a module owns"),
    "deps": ("macro", "external dependencies read from the manifest (not modeled yet)"),
    "test_functions": ("macro", "rco tests selects test functions, not whole test files"),
    "vis": ("micro", "visibility other than the language default public, as attrs.vis"),
    "decorators": ("micro", "decorators, annotations or attributes on a node, as attrs.decorators"),
    "externals": ("macro", "normalized external imports per file (packages, crates, namespaces), rco map --imports"),
}

_DB = "table view column index procedure owns.tables"
_CLI_HTTP = "command flag route owns.commands owns.routes"
_TODO = "lines entry_points deps"  # what c and sh still lack

# language -> status -> items, space separated; every item appears once per language
CONTRACTS: dict[str, dict[str, str]] = {
    "python": {
        "required": f"class function method field constant {_CLI_HTTP} sig doc lines edges entry_points "
                    "test_functions decorators externals",
        "planned": "deps",
        "n/a": f"vis export {_DB}",
    },
    "js": {
        "required": "vis class function method field constant command flag route sig doc edges owns.commands owns.routes test_functions decorators externals",
        "planned": "lines entry_points deps",
        "n/a": f"export {_DB}",
    },
    "go": {
        # cobra gives command, flag, owns.commands and, through the root command, entry_points
        "required": "class function method field constant command flag route owns.commands owns.routes entry_points sig doc edges test_functions externals",
        "planned": "lines deps",
        "n/a": f"vis export {_DB} decorators",
    },
    "java": {
        "required": "vis class method field constant command flag route sig doc edges owns.commands owns.routes entry_points test_functions decorators externals",
        "planned": "lines deps",
        "n/a": f"function export {_DB}",
    },
    "csharp": {
        "required": "vis class method field constant command flag route owns.commands owns.routes entry_points sig doc edges test_functions decorators externals",
        "planned": "lines deps",
        "n/a": f"function export {_DB}",
    },
    "kotlin": {
        "required": "vis class function method field constant command flag route sig doc edges owns.commands owns.routes entry_points test_functions decorators externals",
        "planned": "lines deps",
        "n/a": f"export {_DB}",
    },
    "php": {
        "required": "vis class function method field constant command flag route owns.commands owns.routes entry_points sig doc edges test_functions decorators externals",
        "planned": "lines deps",
        "n/a": f"export {_DB}",
    },
    "ruby": {
        "required": "vis class function method field constant command flag route owns.commands owns.routes entry_points sig doc edges test_functions externals",
        "planned": "lines deps decorators",
        "n/a": f"export {_DB}",
    },
    "rust": {
        "required": "vis class function method field constant command flag route sig doc edges owns.commands owns.routes entry_points test_functions externals",
        "planned": "lines deps",
        "optional": "decorators",  # attrs.derive and attrs.cfg carry Rust attributes, not attrs.decorators
        "n/a": f"export {_DB}",
    },
    "swift": {
        "required": "vis class function method field constant command flag route owns.commands owns.routes entry_points sig doc edges test_functions decorators externals",
        "planned": "lines deps",
        "n/a": f"export {_DB}",
    },
    "c": {
        "required": "class function field constant sig doc edges test_functions externals",
        "planned": f"command flag owns.commands {_TODO}",
        "optional": "method",
        "n/a": f"vis export route owns.routes {_DB} decorators",
    },
    "sh": {
        "required": "function sig doc edges",
        "planned": "command flag owns.commands lines entry_points externals",
        "n/a": f"vis class method field constant export route owns.routes deps test_functions {_DB} decorators",
    },
    "pyi": {
        "required": "class function method field constant sig doc lines decorators externals",
        "optional": "edges",
        "n/a": f"vis export {_CLI_HTTP} entry_points deps test_functions {_DB}",
    },
    "sfc": {
        "required": "class field constant sig doc edges externals",
        "planned": "lines",
        "optional": "function",
        "n/a": f"vis method export {_CLI_HTTP} entry_points deps test_functions {_DB} decorators",
    },
    "css": {
        "required": "field constant doc edges",
        "planned": "lines externals",
        "n/a": f"vis class function method export sig {_CLI_HTTP} entry_points deps test_functions {_DB} decorators",
    },
    "sql": {
        "required": "table view column index procedure owns.tables sig doc",
        "planned": "lines",
        "n/a": f"vis class function method field constant export {_CLI_HTTP} edges entry_points deps "
               "test_functions decorators externals",
    },
    "docker": {
        "required": "class function field constant sig doc externals",
        "planned": "lines entry_points",
        "optional": "edges",
        "n/a": f"vis method export {_CLI_HTTP} deps test_functions {_DB} decorators",
    },
    "proto": {
        "required": "class field method sig doc edges",
        "planned": "lines externals",
        "optional": "constant",
        "n/a": f"vis function export {_CLI_HTTP} entry_points deps test_functions {_DB} decorators",
    },
    "graphql": {
        "required": "class field sig doc edges",
        "planned": "lines externals",
        "n/a": f"vis function method constant export {_CLI_HTTP} entry_points deps test_functions {_DB} decorators",
    },
    "terraform": {
        "required": "class field constant export sig doc edges",
        "planned": "lines deps externals",
        "optional": "function",  # a `run` block of a .tftest.hcl file
        "n/a": f"vis method {_CLI_HTTP} entry_points test_functions {_DB} decorators",
    },
    "cobol": {
        "required": "class field procedure sig doc edges",
        "planned": "lines externals",
        "n/a": "vis function method constant export command flag route owns.commands owns.routes table view "
               "column index owns.tables entry_points deps test_functions decorators",
    },
}


# Type shapes. language -> shape -> (status, how the language's own Tree nodes spell it): a class node
# whose attrs.kind is one of the words, or `attr:NAME` for a class node with that attr set. A required
# or planned shape names its spelling; the enum spelling is also what shape.enum_members looks under.
# A shape missing here is n/a for the language (it has no such construct).
SHAPES: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {
    "python": {"struct": ("required", ("struct",)), "interface": ("required", ("protocol",)),
               "enum": ("required", ("enum",)), "enum_members": ("required", ("enum",)),
               "alias": ("required", ("alias",))},
    "pyi": {"struct": ("required", ("struct",)), "interface": ("required", ("protocol",)),
            "enum": ("required", ("enum",)), "enum_members": ("required", ("enum",)),
            "alias": ("required", ("alias",))},
    "js": {"interface": ("required", ("interface",)), "enum": ("required", ("enum",)),
           "enum_members": ("required", ("enum",)), "alias": ("required", ("type",))},
    "go": {"struct": ("required", ("struct",)), "interface": ("required", ("interface",)),
           "alias": ("required", ("alias",))},
    "java": {"struct": ("required", ("record",)), "interface": ("required", ("interface",)),
             "enum": ("required", ("enum",)), "enum_members": ("required", ("enum",))},
    "csharp": {"struct": ("required", ("struct", "record")), "interface": ("required", ("interface",)),
               "enum": ("required", ("enum",)), "enum_members": ("required", ("enum",))},
    "kotlin": {"struct": ("required", ("attr:data",)), "interface": ("required", ("interface",)),
               "enum": ("required", ("enum",)), "enum_members": ("required", ("enum",)),
               "alias": ("required", ("typealias",))},
    "php": {"interface": ("required", ("interface", "trait")), "enum": ("required", ("enum",)),
            "enum_members": ("required", ("enum",))},
    "ruby": {"struct": ("required", ("struct",))},
    "rust": {"struct": ("required", ("struct", "union")), "interface": ("required", ("trait",)),
             "enum": ("required", ("enum",)), "enum_members": ("required", ("enum",)),
             "alias": ("required", ("type",))},
    "swift": {"struct": ("required", ("struct",)), "interface": ("required", ("protocol",)),
              "enum": ("required", ("enum",)), "enum_members": ("required", ("enum",)),
              "alias": ("required", ("typealias",))},
    "c": {"struct": ("required", ("struct", "union")), "enum": ("required", ("enum",)),
          "enum_members": ("required", ("enum",)), "alias": ("required", ("typedef",))},
    "proto": {"struct": ("required", ("message",)), "enum": ("required", ("enum",)),
              "enum_members": ("required", ("enum",))},
    "graphql": {"struct": ("required", ("type", "input")), "interface": ("required", ("interface",)),
                "enum": ("required", ("enum",)), "enum_members": ("required", ("enum",))},
    "sfc": {"interface": ("optional", ("interface",))},
}
SHAPE_ITEMS = tuple(i for i in ITEMS if i.startswith("shape."))


def cells(lang: str) -> dict[str, str]:
    """item -> status for one language."""
    out = {item: status for status, items in CONTRACTS[lang].items() for item in items.split()}
    for item in SHAPE_ITEMS:
        out[item] = SHAPES.get(lang, {}).get(item.split(".", 1)[1], ("n/a", ()))[0]
    return out


NAMES: dict[str, str] = {  # language -> the name the README uses
    "python": "Python", "js": "JavaScript and TypeScript", "go": "Go", "java": "Java", "csharp": "C#",
    "kotlin": "Kotlin", "php": "PHP", "ruby": "Ruby", "rust": "Rust", "swift": "Swift", "c": "C and C++",
    "sh": "shell, PowerShell", "pyi": "Stub files (`.pyi`)", "sfc": "Vue, Svelte and Astro", "css": "CSS",
    "sql": "SQL", "docker": "Docker", "proto": "Protocol Buffers", "graphql": "GraphQL",
    "terraform": "Terraform and OpenTofu", "cobol": "COBOL",
}
