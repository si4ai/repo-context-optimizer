#!/bin/sh
# list, search and get on `rco map` JSON, with jq and no rco code (card 1391).
#
# usage: rco map > map.json
#        sh map-lookup.sh list [KIND|PATH] < map.json
#        sh map-lookup.sh search REGEX < map.json
#        sh map-lookup.sh get NAME < map.json
#
# Prints a JSON list of the map's node objects, each with its file as
# "path" when it has none and its "module" when the map left it out (a node
# leaves it out when it equals its parent's; a top node's parent is its
# tree), the same list as
# `rco map --list`, `--search` or `--get`. Nodes are walked depth first
# over trees[].nodes[], then parts[].nodes[], and their children. get is always a list: names
# collide.
set -eu
op=${1:-}
arg=${2:-}
case "$op" in
  list) ;;
  search|get) [ -n "$arg" ] || { echo "$op needs an argument" >&2; exit 2; } ;;
  *) echo "usage: map-lookup.sh list [KIND|PATH] | search REGEX | get NAME  < map.json" >&2; exit 2 ;;
esac
exec jq -c --arg op "$op" --arg arg "$arg" '
  def nodes($file; $mod): ((.path // "") | if . == "" then $file else . end) as $here
    | (if has("module") then .module else $mod end) as $m
    | {n: (. + (if (.path // "") == "" and $here != "" then {path: $here} else {} end)
            + (if has("module") or $m == "" then {} else {module: $m} end)), f: $here},
      ((.children // [])[] | nodes($here; $m));
  [(.trees[] | (.module // "") as $tm | .nodes[] | nodes(""; $tm)),
   (.parts[] | .path as $p | .nodes[] | nodes($p; ""))] as $all
  | if $op == "list" then
      if $arg == "" then [$all[].n]
      elif any($all[]; .n.kind == $arg) then [$all[] | select(.n.kind == $arg) | .n]
      else ($arg | rtrimstr("/") + "/") as $d
        | [$all[] | select(.f == $arg or (.f | startswith($d))) | .n]
      end
    elif $op == "search" then [$all[] | select(((.n.name // "") | test($arg)) or ((.n.module // "") != "" and (.n.module | test($arg)))) | .n]
    else [$all[] | select(.n.name == $arg or ((.n.module // "") != "" and .n.module == $arg)) | .n]
    end'
