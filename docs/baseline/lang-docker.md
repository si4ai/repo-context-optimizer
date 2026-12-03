# Docker replay (0.2.0)

Method: the same per-commit measure as the [CSS replay](lang-css.md):
`rco replay`'s `rco.measure.replay._one` at rco `8730f35`, with this
branch's `src/rco/lang/docker` (parse, extract, edges at `0b2fd01`) and its
registry entry grafted on, tiktoken `o200k_base`, budget 12000, at most 200
code files per commit. Without rco is the changed files, plus one import
hop, plus the importers of a changed public signature; with rco is the pack
plus the changed files. A skipped pack is a tie. Only Docker files count as
code (the "Docker only" view): the changed Dockerfiles and Compose files,
their edges (COPY/ADD sources, a Compose file's Dockerfiles, `env_file`,
`include`, `extends`) and their importers. This is what Docker support adds
on its own; `8730f35` with no graft counts none of these commits.

## docker/awesome-compose

| item | value |
|---|---|
| repo | docker/awesome-compose, head pinned at `2fee7d3e736cd8a6576bdbc8ac8b85508b5f5959` (2026-11-30), full clone, 74 Docker files (Dockerfiles and Compose files) |
| commits | 215 non-merge commits since 2020-01-01; 121 touch a Docker file and are replayed, 94 change no Docker file |

| view | better / worse / tie | median without | median with | saving (median of arms) | per commit, median | per commit, median (no ties) | total |
|---|---|---|---|---|---|---|---|
| Docker only | 43 / 13 / 65 | 512 | 420 | 18.0% | 0.0% | 29.8% (n=56, from -81.8% to 99.8%) | 70.9% |

How to read it:

- 65 of 121 commits are ties: the pack skipped (nothing worth outlining
  beside the changed files), so with rco equals without.
- The 13 losses are small Dockerfiles whose pack header and outline cost
  more than the one or two files it replaces (the largest loss is 88
  tokens).
- The total is not the headline. A directory source (`COPY ./app /app`)
  links every file under it, so "without" counts a whole application
  directory as one import hop: the three largest commits read 0.9 to 1.6
  million tokens without rco. An agent editing a Dockerfile does not read
  all of that. With directory sources linking nothing, the same commits
  give 17.5% (median of arms), 30 / 11 / 80, and 59.3% total.

Evidence: `ac-dockeronly.json` and `ac-dockeronly-nodir.json` (the
directory variant), with `drive.py` and `stats.py`, in the measuring
box's `bui71/bench` folder.

## Compose anchors (0.2.1, card 1430)

Same method, Docker only, Compose files as the pathspec (`*compose*.y*ml`),
non-merge commits since 2023-01-01. Before is `src/rco/lang/docker` at
`c082ebd` grafted on `8730f35`; after is the card 1430 branch's, which reads
anchors, aliases and merge keys.

| repo | head (pinned) | commits | before: median of arms, better / worse / tie | after: median of arms, better / worse / tie | after: per-commit median, total |
|---|---|---|---|---|---|
| getsentry/self-hosted | `f2ffd2091d51be531a2cd8208c724a9d97150f6a` | 172 (3 more excluded) | 1.0%, 172 / 0 / 0 | 2.6%, 172 / 0 / 0 | 2.3%, 2.2% |
| netbox-community/netbox-docker | `43db6086490e3914816f33ecccd318416a34bfb6` | 62 | 0.0%, 8 / 0 / 54 | 0.0%, 8 / 0 / 54 | 0.0%, 44.6% |

- self-hosted shares `x-sentry-defaults`, `x-snuba-defaults` and smaller
  `x-` blocks across its services; before, 44 of its services read with a
  missing image, build or depends_on. Its median "without" grows from 8923
  to 9176 tokens with the new edges, and the pack outlines them.
- netbox-docker shares its `netbox` service through an anchor (3 services
  read differently before), but 54 of its 62 commits are ties (the pack
  skipped) before and after, so the median does not move.

Parser check: every Compose file at the pinned heads of the two repos
above, apache/airflow (`122a59a`) and docker/awesome-compose (`2fee7d3`),
49 files and 168 services, read by rco and by PyYAML `safe_load`, compared
on image, build, depends_on, env_file and extends: 59 services differed
before, 0 after.

Evidence: `sentry-before.json`, `sentry-after.json`, `netbox-before.json`,
`netbox-after.json`, `yaml-before.json`, `yaml-after.json`, with
`drive.py`, `stats.py` and `yamlcheck.py`, in the measuring box's
`c1430-bench` folder.
