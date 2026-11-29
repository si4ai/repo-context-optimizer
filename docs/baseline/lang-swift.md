# Swift replay (card 1367)

Method: `rco replay`'s per-commit measure (`rco.measure.replay._one`), tiktoken
`o200k_base`, budget 12000, at most 200 code files per commit. The files
counted are `rco.measure.meter.read_set` (card 1359): without rco is the
changed files, plus one import hop, plus the importers of a changed public
signature; with rco is the pack plus the changed files. A skipped pack is a
tie.

Window: Alamofire changes slowly (1 code commit since 2026-11-01, 14 since
2026-01-01), so this replay takes the newest 100 non-merge code commits
(`--last 100`, 2022-04-28 to 2026-11-27) instead of the since-2026-11-01
window of the other language replays.

## Alamofire/Alamofire

| item | value |
|---|---|
| repo | Alamofire/Alamofire, head pinned at `d0c82bba2866cf4e62da6e7f49c2b7f0f050c9ca` (2026-11-27), 600-commit shallow clone, 101 `.swift` files (44 in the `Alamofire` target `Source/`, 45 in `AlamofireTests` `Tests/`) |
| commits | the newest 100 non-merge code commits; 100 replayed, 0 skipped |
| losses (with > without) | 0 |
| ties (skipped packs) | 11 |
| median tokens without rco | 77,232.5 |
| median tokens with rco | 25,962.5 |
| saving (median with against median without) | 66.4% |
| saving per commit, median | 55.7% (smallest 0.0%, a tie) |
| median files in the import hop | 6.5 |
| commits where importers were added | 32 (1,326 changed-name call sites in importers, found in 27 commits; 2 are in the pack, which does not carry call-site lines yet, card 1360) |

Rerun: `git clone --depth 600 https://github.com/Alamofire/Alamofire`, check
out `d0c82bba2866`, then `rco replay --last 100 --max-files 200 --budget 12000
--format json`.

Edges: Package.swift is read as text. Alamofire declares two targets,
`Alamofire` (`path: "Source"`) and `AlamofireTests` (`path: "Tests"`); the
`Example` and `watchOS Example` app folders sit under no target and are a
module each (best effort). A file of `Source/` reaches the files of `Source/`
that declare a top-level name it uses, as Swift needs no import inside a
module. A test with `import Alamofire` reaches the files that declare a
public name it uses; `@testable import Alamofire` also counts internal
names.

### How much of the saving comes from same-module edges

The same replay with edges from `import` statements only (no same-module
names), so a file of `Source/` has no edges and a test only reaches
`Source/` through its import:

| edges | median without | median with | saving | losses | ties | median import hop |
|---|---|---|---|---|---|---|
| imports and same-module names (shipped) | 77,232.5 | 25,962.5 | 66.4% | 0 | 11 | 6.5 |
| imports only | 54,433.5 | 28,054 | 48.5% | 0 | 52 | 0 |

## Limits

- The pack is aimed at exactly the files the commit changed, as for every
  replay; this is an estimate, not an agent measurement.
- One library with one source module. A SwiftPM repo with many targets, or
  an Xcode project with no Package.swift, is less tested; the top-level
  folder rule for the latter is a guess.
- Public means `open`, `public` or `package`; internal and private names are
  not in the Tree (internal top-level names still count as same-module
  edges).
- A member added in an `extension` of a type declared in another file is
  not a top-level name, so a file that only calls that member gets no edge
  to the extension's file.
- The window reaches back to 2022, so older commits are measured on code
  that has since changed; the pinned head makes the run repeatable.
