# Open questions

- **PyPI package name.** The package is on PyPI as `repo-context-optimizer` (installs the `rco` command).
- **Which prose pieces truly need an LLM.** Find out empirically: ship Phase 1 with no LLM, then see what cold agents still ask for or get wrong.
- **Default `--budget`.** There is none now (card 1388): `rco map` has no budget and cuts nothing. A `--for` map holds the owners, their one-hop Forest lines and the imported files' Trees; without `--for` it holds every stored Tree.
