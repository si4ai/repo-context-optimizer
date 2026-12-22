# Multi-language review: TypeScript, Go, and Rust (card 1423)

Verification of `rco` commands (`map`, `tree`, `forest`, `diff`, `tests`,
`tests --os`, `touch`, `suspects`, `fingerprint --source-strings`, and
`map --doc-sync`) on three pinned public repositories.

## pinned repositories

| language | repository | commit | files |
|---|---|---|---|
| typescript | `unjs/pathe` | `bc7477a` | 25 |
| go | `google/uuid` | `2d3c2a9` | 33 |
| rust | `anyhow` (Rust crate) | `cc48547` | 54 |

## command matrix (after fixes)

| command | typescript (`pathe`) | go (`uuid`) | rust (`anyhow`) |
|---|---|---|---|
| `rco map --format md` | exit 0 (2,614 chars) | exit 0 (11,168 chars) | exit 0 (11,415 chars) |
| `rco tree` | exit 0 (7,526 chars) | exit 0 (26,993 chars) | exit 0 (31,992 chars) |
| `rco forest` | exit 0 (515 chars) | exit 0 (722 chars) | exit 0 (1,157 chars) |
| `rco diff HEAD~1 HEAD` | exit 0 (0 contract changes) | exit 1 (7 contract changes) | exit 0 (body-only) |
| `rco tests HEAD~1 HEAD` | exit 0 (4/4 via `package.json`) | exit 0 (7/7 tests) | exit 0 (13/14 tests) |
| `rco tests --os windows` | exit 0 (0/4) | exit 0 (0/7) | exit 0 (0/14) |
| `rco touch SYMBOL` | exit 0 (`normalizeWindowsPath`: 4 files, 3/4 tests) | exit 0 (`NewRandom`: 16 files, 7/7 tests) | exit 0 (`src/error.rs:context`: 18 files, 13/14 tests) |
| `rco suspects` | exit 0 (0 findings) | exit 0 (0 findings) | exit 0 (5 medium findings) |
| `rco map --doc-sync` | exit 0 | exit 0 | exit 0 |

## concrete bugs found and fixed

1. **`rco touch` only indexed Python files.** `src/rco/ci/touch.py` parsed only Python paths via `nodes.parse_in`, returning 0 matches for every TypeScript, Go, and Rust symbol. Fixed by indexing non-Python code files through `rco.registry.lang_of` + `rco.registry.pick(...).extractor` (no language branches) and feeding matched files into `affected.selection`.
2. **`rco tests --os` failed on single-branch or detached-HEAD checkouts.** Without a diff range, `src/rco/ci/os_select.py` called `resolve_range(repo, None, head, snapshot)`, which errored when no `origin/HEAD`, `main`, or `master` ref existed. Fixed by resolving `head or "HEAD"` directly with `gitread.resolve`.
3. **Python-centric CLI flags and help text.** Generalized `rco fingerprint --py-strings` to `--source-strings` (keeping `--py-strings` as a deprecated alias, removing the `.py` suffix check and exemption in `tests/test_no_language_branches.py`) and removed Python-only phrasing from `rco tests --list` and `rco touch` help text.
