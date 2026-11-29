# Ruby replay (card 1366)

Method: `rco replay`'s per-commit measure (`rco.measure.replay._one`), tiktoken
`o200k_base`, budget 12000, non-merge code commits since 2026-11-01, at
most 200 code files per commit. The files counted are `rco.measure.meter.read_set`
(card 1359): without rco is the changed files, plus one import hop, plus the
importers of a changed public signature; with rco is the pack plus the
changed files. A skipped pack is a tie.

## rubocop/rubocop

| item | value |
|---|---|
| repo | rubocop/rubocop, head pinned at `c2d511d766b9b585dd5e07086d6cf3ace86882cf` (2026-11-29), shallow clone since 2026-10-15 (616 commits), 1,800 `.rb` files |
| commits | 326 non-merge commits since 2026-11-01; 317 touch code, 317 replayed, none over 200 files |
| losses (with > without) | 0 |
| ties (skipped packs) | 4 |
| median tokens without rco | 16,618 |
| median tokens with rco | 11,077 |
| saving (median with against median without) | 33.3% |
| saving per commit, median | 30.2% (smallest 0.0%, a tie) |
| median files in the import hop | 5 |
| commits where importers were added | 55 (51 changed-name call sites in importers, found in 9 of those commits; the pack does not carry call-site lines yet, card 1360) |

Edges: `require_relative` with a literal path resolves from the file's own
directory; `require`, `autoload` and `load` resolve against the load paths
(`lib/`, rspec's `spec/` and minitest's `test/` beside the repo root and
each Gemfile, gemspec or Rakefile, the gemspec `require_paths`, and
`$LOAD_PATH` or `-I` entries those files name). An interpolated or
computed path adds no edge. A constant the file names resolves the way
Ruby looks it up, innermost class or module first, to the file that
defines it; a module that only holds other types (`RuboCop::Cop`, reopened
in every cop) is not a definition.

### How much of the saving comes from constant edges

rubocop loads its files from one place: `lib/rubocop.rb` has a
`require_relative` for every file, and a cop or a spec requires nothing.
With only the card's `require` rules, a changed cop imports no file and
the pack is skipped. The same replay with constant edges turned off:

| edges | median without | median with | saving | losses | ties | median import hop |
|---|---|---|---|---|---|---|
| requires and constants (shipped) | 16,618 | 11,077 | 33.3% | 0 | 4 | 5 |
| `require` / `autoload` / `load` only | 7,244 | 7,151 | 1.3% | 0 | 303 | 0 |

On a repo like rubocop the require rules alone show no value (303 of 317
commits tie); the saving comes from constant lookup, which reads a cop's
`< Base`, `include RangeHelp` and a spec's `RuboCop::Cop::Style::X`.
A gem whose files require each other would show more from the require
rules.

## Limits

- The pack is aimed at exactly the files the commit changed, as for every
  replay; this is an estimate, not an agent measurement.
- 317 code commits on one gem. Most change a cop and its spec, which
  import only a few files each (a median of 5), so the saving is lower
  than for the Java, C# and PHP replays.
- Public means not `private`; private methods are not in the Tree (they
  still count as edges). Methods made by metaprogramming
  (`define_method`, `def_node_matcher`, `Struct.new` members) are not in
  the Tree. Constants are matched by name in Ruby's lexical scope, not
  through superclass or mixin lookup, and `const_get` is not followed.
- The scanner is best effort where Ruby's grammar is irregular (a `/` or
  `%` after a bare method name); on rubocop every class, module and def
  block closes at the `end` with its own indentation (49,032 keyword
  blocks in 1,800 files).
- One shallow clone. The pinned head makes the run repeatable: check out
  `c2d511d766b9`, then rerun this replay.
