#!/usr/bin/env python3
"""list, search and get on `rco map` JSON, with no rco code (card 1391).

usage: rco map > map.json
       python3 map-lookup.py list [KIND|PATH] < map.json
       python3 map-lookup.py search REGEX < map.json
       python3 map-lookup.py get NAME < map.json

Prints a JSON list of the map's node objects, each with its file as
"path" when it has none and its "module" when the map left it out (a node
leaves it out when it equals its parent's; a top node's parent is its tree),
the same list as
`rco map --list`, `--search` or `--get`. Nodes are walked depth first
over trees[].nodes[], then parts[].nodes[], and their children. get is always a list: names
collide.
"""
import json
import re
import sys


def walk(m):
    """(node, file, module) triples; file and module are the node's own or its nearest ancestor's."""
    def go(nodes, file, module):
        for n in nodes:
            here = n.get("path") or file
            mod = n["module"] if "module" in n else module
            yield n, here, mod
            yield from go(n.get("children") or [], here, mod)
    for t in m["trees"]:
        yield from go(t["nodes"], "", t.get("module") or "")
    for f in m["parts"]:  # the --for files' own nodes
        yield from go(f["nodes"], f["path"], "")


def _matches(n, rx):
    if rx.search(n.get("name") or ""):
        return True
    mod = n.get("module") or ""
    return bool(mod) and rx.search(mod) is not None


def _at(n, file, module):
    add = {}
    if file and not n.get("path"):
        add["path"] = file
    if module and "module" not in n:
        add["module"] = module
    return {**n, **add} if add else n


def lookup(m, op, arg=None):
    # each node with its file as "path" and its module as "module" when it has none (cards 1409, 1392)
    pairs = [(_at(n, f, mod), f) for n, f, mod in walk(m)]
    if op == "list":
        if not arg:
            return [n for n, _ in pairs]
        if any(n.get("kind") == arg for n, _ in pairs):
            return [n for n, _ in pairs if n.get("kind") == arg]
        d = arg.rstrip("/") + "/"
        return [n for n, f in pairs if f == arg or f.startswith(d)]
    if op == "search":
        rx = re.compile(arg)
        return [n for n, _ in pairs if _matches(n, rx)]
    if op == "get":
        return [n for n, _ in pairs if n.get("name") == arg or n.get("module") == arg]
    raise SystemExit(f"unknown operation {op!r}: use list, search or get")


def main(argv):
    if not argv or argv[0] not in ("list", "search", "get") or (argv[0] != "list" and len(argv) != 2):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    m = json.load(sys.stdin)
    found = lookup(m, argv[0], argv[1] if len(argv) > 1 else None)
    json.dump(found, sys.stdout, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
