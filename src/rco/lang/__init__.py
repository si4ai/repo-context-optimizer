"""RCO solves one problem for every language: find a file's contract and its links to other files. The shared code (`engine.py`, `brace.py`, `common.py`, `facts.py`, and the shared resolvers) does that work. A language folder holds only what is truly different about it: its import syntax, package rules and quirks. Start from `lang/go/`. Before writing a walker, resolver or tokenizer, look for one in the shared files. When a second language needs the same thing, move it into the shared files instead of copying it.

The LANGUAGE spec for each language lives in rco.registry: a base spec with
per-language overrides, and is_test as patterns. A language folder keeps
extract.py and edges.py (Python also keeps its routes, CLI and entry points).
SQL is a registry language: its files link by includes and by the tables, views and routines they name.
Java and Kotlin share the JVM class lookup in rco.lang.jvm, and the
package and path families share rco.lang.resolve_package and
rco.lang.resolve_path. rco.registry picks a spec by repo type and language.
"""
