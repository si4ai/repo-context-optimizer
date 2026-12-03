# CSS replay (card 1369)

Method: `rco replay`'s per-commit measure (`rco.measure.replay._one`), tiktoken
`o200k_base`, budget 12000, non-merge commits that touch a stylesheet, at
most 200 code files per commit. The files counted are
`rco.measure.meter.read_set` (card 1359): without rco is the changed files,
plus one import hop, plus the importers of a changed public signature; with
rco is the pack plus the changed files. A skipped pack is a tie.

Two views of each commit:

- CSS only: only `.css` files count as code (the changed stylesheets, their
  `@import` hop and their importers). This is what CSS support adds on its
  own; the card asks for this A/B first.
- whole commit: every code file the commit changed, CSS included, as `rco
  replay` now sees it. The same commits on main (`921546f`, no CSS) are the
  baseline.

## mozilla/pdf.js `web/*.css`

| item | value |
|---|---|
| repo | mozilla/pdf.js, head pinned at `62f8448934867792e3708bf53d1a912a9a46c21a` (2026-11-29), shallow clone since 2026-06-01 (1,851 commits), 30 `web/*.css` files |
| commits | 39 non-merge commits since 2026-06-01 touch `web/*.css`; 38 replayed, 1 at the shallow boundary |

| view | losses | ties (skipped packs) | median without | median with | saving | per commit, median (no ties) | median import hop |
|---|---|---|---|---|---|---|---|
| CSS only | 0 | 14 | 16,803 | 10,634 (10,633.5) | 36.7% | 26.9% (smallest 5.8%) | 2 |
| whole commit | 0 | 4 | 85,094 | 39,702 | 53.3% | 57.2% (smallest 6.3%) | 14.5 |

The 14 CSS-only ties are commits whose stylesheets import nothing (most
`web/*.css` files are leaves: `pdf_viewer.css`, `viewer.css` and the
annotation editor files hold the `@import` lines). On the 24 commits that
main also replays (the other 14 change CSS only, which main does not count
as code), the whole-commit saving per commit is 59.7% on main and 60.9% with
CSS; no commit loses, and the most a commit's saving shrinks is 76 tokens
(the stylesheet path in the pack header).

## the-mill Wall stylesheets

| item | value |
|---|---|
| repo | si4ai/the-mill, head pinned at `f6daf9850f8cf3a26df21ceca609a2f8075af7b0` (2026-11-27), full clone, 12 `.css` files under `agent_coord/web/wall_ui/` |
| commits | 43 non-merge commits since 2026-11-01 touch a stylesheet; all 43 replayed |

| view | losses | ties (skipped packs) | median without | median with | saving | median import hop |
|---|---|---|---|---|---|---|
| CSS only | 0 | 43 | 19,413 | 19,413 | 0.0% | 0 |
| whole commit | 0 | 33 | 110,487 | 110,487 | 0.0% | 0 |

No Wall stylesheet has an `@import` or a `url()` of another stylesheet; the
pages link them from HTML and JS. So every CSS-only pack skips (a tie), and
CSS support changes nothing here but the Tree, which now lists each
stylesheet's selectors and `:root` custom properties (theme tokens). On the
whole commits main has the same 33 ties and 0.0%; no commit loses, and the
most a commit's saving shrinks is 24 tokens.

## Result

0 losses on both repos. Median saving 36.7% CSS only on pdf.js and 0.0% on
the-mill Wall (all ties). CSS stays supported: the card's drop rule (savings
near zero, or a loss that cannot be fixed) does not hold, since pdf.js gains
and nothing loses. The value comes only from `@import` chains; a repo that
links its stylesheets from HTML or JS sees ties. Class and id links from
HTML, JS and TS (optional on the card) are not built: the CSS-only replay
shows no loss to fix, and the-mill would need them to gain at all.

## Limits

- The pack is aimed at exactly the files the commit changed, as for every
  replay; this is an estimate, not an agent measurement.
- Only top-level statements are read. Rules nested with CSS nesting or
  inside `@media` are not in the Tree, and a stylesheet that is one big
  nested block shows one line.
- Custom properties count only in a top-level `:root`, `:host` or `html`
  rule (or one directly inside a top-level at-rule); one set on a class is
  not contract.
- `.scss`, `.less` and CSS in HTML `<style>` or JS strings are not read.
- One shallow clone of pdf.js and one clone of the-mill. The pinned heads
  make the run repeatable: check out each head, then rerun this replay.
