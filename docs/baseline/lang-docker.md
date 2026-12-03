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
