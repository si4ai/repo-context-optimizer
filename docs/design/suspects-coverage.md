# Suspects coverage matrix

What `rco suspects` is meant to cover, one row per thing, and which pattern level reads it (card 1498). `rco suspects` cuts what a model reads to review code for malice. It lists candidates to read; a hit is not a verdict and no hit is not one either.

## Pattern levels

| Level | Reads | Example shapes |
|---|---|---|
| text | the bytes of a file, line by line | encoded blobs, high-entropy strings, a string rebuilt from pieces |
| structure | what runs, and when | what runs at install or import, `exec` fed by decoded data |
| behavior | capabilities and flows on rco's graph | a file that has both network and process power, a source reaching a sink |

## IN: rows rco covers

| Row | Level | Note |
|---|---|---|
| install hooks | structure | files and manifest fields the package manager runs at install |
| import-time payloads | structure, behavior | code that runs when a module is imported, and what it reaches |
| download-and-execute | text, structure, behavior | a fetch whose result is run; the pair is the signal |
| env and credential exfiltration | behavior | a read of the environment or a credential file that reaches the network |
| typosquat by name similarity | text | the package name against well-known names, by edit distance; no list of bad packages |
| obfuscation | text, structure | encoded blobs, entropy, rebuilt strings, `exec` fed by decoded data |
| backdoors and time bombs | structure, behavior | a hidden auth path, or an action gated on a date, host or counter |
| miners | text, behavior | pool addresses and miner command shapes, and sustained compute with network |
| destructive logic | structure, behavior | recursive deletes, disk wipes and overwrites outside the package |
| persistence | structure, behavior | writes to startup, scheduler, shell profile or service locations |
| malicious workflow steps or PRs | structure | CI steps that fetch and run, or widen permissions, in a changed workflow |
| compromised-version capability changes | behavior | a capability set that grew between two versions of the same package |
| vendored code | structure | bundled third-party code and minified files, read as their own unit |
| shipped binaries | structure | executables and libraries in a source package, listed and sized, not decoded |
| spyware | behavior | capture of screen, keys, clipboard or files that reaches the network |

## OUT: GitHub covers it, so rco has no rule and no lookup

| Row | Why it is out |
|---|---|
| known-bad or vulnerable versions | an advisory lookup; rco keeps no known-bad list |
| leaked secrets | secret scanning covers it; credential shapes are not an rco rule |
| own-code and workflow vulnerabilities | code scanning covers it; tainted input is not an rco rule |
| dependency hygiene | the dependency graph and its alerts cover it; pinning is not an rco rule |

## Notes

- A rule with no row here, or one that sits in an OUT row, is out of scope. The check that enforces this lands with the rules that use it.
- The level column is the first assignment. A row can gain a level when a measured gap shows it needs one.
- The archive reader (`rco.ci.suspect_archive`) is the input step for these rows: it reads a zip or tar into memory and never extracts, installs, imports or runs a member.
