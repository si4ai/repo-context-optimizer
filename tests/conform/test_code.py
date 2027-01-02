"""code adapter selection through the registry."""
from __future__ import annotations

from rco.conform.code import adapter_for
from rco.conform.python_ast import PythonAstAdapter
from rco.conform.sql import SqlAdapter


def test_adapter_for_known_and_unknown_paths():
    assert isinstance(adapter_for("src/a.py"), PythonAstAdapter)
    assert isinstance(adapter_for("db/schema.sql"), SqlAdapter)
    assert adapter_for("README.md") is None
    assert adapter_for("Makefile") is None
