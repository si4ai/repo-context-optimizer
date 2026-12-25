"""Shared regexes and name sets for the doc-sync checks."""
from __future__ import annotations

import re
import sys

_CODE_NODE_KINDS = frozenset({
    "pymodule", "srcmodule", "command", "route", "table", "class", "function", "export",
})
_SKIP_FOREST_PARTS = frozenset({
    "test", "tests", "fixture", "fixtures", "testdata", "docs", "doc",
})
_DOTTED_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+$")
_QUAL_SYM_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])([A-Za-z_][A-Za-z0-9_]*(?:(?:\.|::|#|\\)[A-Za-z_][A-Za-z0-9_]*)+)(\(\))?(?![A-Za-z0-9_./-])"
)
_MEMBER_SEP_RE = re.compile(r"::|#")  # Foo::bar (C++, Rust, PHP, Ruby) and Foo#bar (Ruby, Javadoc)
_SHELL_SEP_RE = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")
_PLACEHOLDER_CHARS = frozenset("*?<>{}$")
_FILE_EXTS = frozenset({
    "md", "markdown", "json", "toml", "yml", "yaml", "txt", "db", "lock", "cfg", "ini",
    "csv", "html", "xml", "env", "log", "sock", "map", "forest", "out", "in", "bak",
    "tmp", "whl", "gz", "zip", "sh", "py", "js", "ts", "tsx", "jsx", "css", "sql",
    "svg", "png", "jpg", "jpeg", "gif", "pdf", "rst", "tex",
})
_SHELL_FENCES = frozenset({
    "", "sh", "bash", "shell", "zsh", "fish", "console", "terminal",
})
_GENERIC_FLAGS = frozenset({
    "--flag", "--flags", "--option", "--options", "--arg", "--args", "--param", "--key",
    "--value", "--foo", "--bar", "--baz", "--xyz", "--...",
})
_STDLIB_NAMES = frozenset(getattr(sys, "stdlib_module_names", ()))
_GENERIC_VAR_NAMES = frozenset({
    "self", "cls", "app", "db", "res", "req", "obj", "data", "cfg", "config", "test", "tests",
    "client", "server", "file", "dir", "item", "row", "node", "tree", "map", "list", "dict",
    "set", "str", "int", "float", "bool", "bytes", "io", "url", "http", "time", "date", "log",
    "git", "cli", "cmd", "env", "opt", "arg", "args", "err", "out", "src", "pkg", "mod",
    "foo", "bar", "baz", "example", "sample", "user", "repo", "path", "root", "ctx", "session",
    "conn", "cursor", "store", "cache", "index", "report", "result", "state", "event", "msg",
    "proc", "sub", "buf", "stream", "reader", "writer", "handler", "runner", "worker", "task",
})
_COMMON_OBJECT_ATTRS = frozenset({
    "keys", "values", "items", "get", "pop", "update", "copy", "clear", "setdefault",
    "append", "extend", "insert", "remove", "sort", "reverse", "count", "index",
    "add", "discard", "union", "intersection", "difference",
    "read", "write", "close", "flush", "seek", "tell", "open",
    "encode", "decode", "strip", "split", "join", "replace", "format", "startswith", "endswith",
    "name", "value", "args", "kwargs", "type", "kind", "id", "path", "data",
    "from_dict", "to_dict", "model_dump", "model_validate", "asdict", "astuple",
})
_ALL_CAPS_RE = re.compile(r"^[A-Z][A-Z0-9_-]*$")
_WELL_KNOWN_CAPS_STEMS = frozenset({
    "README", "LICENSE", "CHANGELOG", "CONTRIBUTING", "SECURITY", "BUILD", "SKILL",
    "AUTHORS", "NOTICE", "PATENTS", "Makefile", "Dockerfile", "AGENTS", "CLAUDE",
})
