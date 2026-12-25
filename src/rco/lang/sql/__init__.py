"""SQL: the schema contract of .sql files (tables, views, columns, indexes, procedures).

A registry language: edges.py links a SQL file to the files it includes and to
the SQL files that define the tables, views and routines it names. extract/
holds the schema extractor, and rco verify reads a schema dump with it.
"""
