# Documentation

- [Commands](commands.md): every command, its options and examples.
- [README command reference](readme-commands.md): the command tables and `rco suspects`, moved from the README.
- [Languages](languages.md): language details and commands by language, moved from the README.
- [Measure and proof](proof.md): the 0.2.4 remeasure with agents, the proof (tokens to finish a task) and how rco is built, moved from the README.
- [Support matrix](support-matrix.md): languages and repo types, with measured token savings.
- [Architecture](architecture.md): the layers and the modules behind each command.
- [Guides](guide/adopting-rco.md): adopting rco, and running it with cloud agents.
- [GitHub setup](github-setup.md): optional repository process, including selective pytest, job-level path selection, fold-only slow checks, and auto-merge.
- [Filters and model warming](design/filters.md): `rco.toml` `[filters]`/`[concepts]` presets (`recall` default, `balanced`, `precision`), precision-vs-recall tradeoff rationale, CLI precedence, and warm model preloading.
- [Design](design/): the spec. Concepts, fingerprints, the incremental update, the output contract and events log, secrets, storage backends, metrics, verification, the roadmap, open questions, merge planning, prior art and process.
- [Suspects coverage matrix](design/suspects-coverage.md): the rows `rco suspects` covers and leaves to GitHub, and the pattern level of each (card 1498).
- [Suspects comparison](baseline/suspects-compare.md): pinned comparison of `rco suspects` against `malcontent`, `guarddog`, `semgrep`, and `zizmor` on seeded and clean sets (card 1486).
- [Baselines](baseline/): measurements and per-language replays, including the [`8730f35` comparison](baseline/main-8730f35-compare.md) and the previous [0.1.8 comparison](baseline/v0.1.8-compare.md). Per-language replay: [Swift](baseline/lang-swift.md). Speed: [0.2.0 vs 0.2.1 wall time and peak memory](baseline/perf-021.md) and [`rco tests` cold time on django](baseline/perf-023-tests-cold.md).
- [Agent remeasure kit](measure/agent-remeasure/): the frozen tasks, answer keys and arm setup for the cold-agent remeasure of every command against normal tools (card 1497).
- [Doc sync against grep](measure/docsync-vs-grep.md): scenario 7 status and the share of doc sections and contracts with no exact link, per language (card 1499).

Older documents, code comments and cards say "the README" for sections that now live in `design/`. Concepts, Fingerprints, Incremental update, Output contract, Events log, Secrets, Storage backends, Metrics, Roadmap, Verification, Open questions, Merge planning, Prior art and Process are files in [design/](design/) with those names. "Just works" is [design/zero-config.md](design/zero-config.md). "Commands" is [commands.md](commands.md).

rco 0.2.2 has eleven commands: map, tree, forest, diff, tests, merge-check, suspects, baseline, verify, fingerprint and init (0.2.1 had nine, without suspects and fingerprint). Measurements in [baseline/](baseline/) name the commands as they were when they ran: pack is now `rco map`, update is `rco map --preload`, replay is `rco baseline`, affected is `rco tests`, live is `rco verify`, triage, notice and plan are `rco merge-check` (plan is `--order`), and pin, drift, check, contract and metrics are gone.
