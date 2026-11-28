"""Languages rco reads, one package each (card 1372).

Each rco.lang.<language> package holds that language's extractor
(extract.py), its import edge rule (edges.py) and, in __init__.py, its
LANGUAGE spec: every algorithm rco runs for the language (rco.lang.spec).
Python adds its routes and CLI extractors and its entry points
(entries.py). rco.lang.sql holds the SQL extractor only: SQL files import
nothing, so SQL has no spec.
They share the scanner in rco.lang.engine, the brace helpers in
rco.lang.brace, the tree helpers in rco.lang.common and the repo facts in
rco.lang.facts; Java and Kotlin share the JVM class lookup in rco.lang.jvm.
rco.registry picks a spec by repo type and language.
"""
