"""SQL: the schema contract of .sql files (tables, views, columns, indexes, procedures).

An extractor only: SQL files import nothing, so SQL is not a registry
language (no edges, no tests, no build files); rco.extract lists its
extractor, and rco verify reads a schema dump with it.
"""
