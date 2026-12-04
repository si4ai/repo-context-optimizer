# Protocol Buffers, generated stubs and GraphQL (cards 1427, 1428)

Measured by asking `rco tests C^ C` for each of the last commits that
touch a matching path, against rco 0.2.0 (before) and this change
(after). A commit that also touches test config still runs every test,
as before.

## feast-dev/feast at `1c6641b36`

30 commits that touch a `.proto` or a `.pyi`.

| | total saving | per-commit median | run-all |
|---|---|---|---|
| before | 3.8% | 0.0% | 29 of 30 |
| after | 66.0% | 87.7% | 8 of 30 |

The 8 run-all commits after also changed a lock, a Makefile, pytest.ini,
or another file with no readers.

## numpy/numpy at `660310cc4d` (`.pyi` only)

30 commits that touch a `.pyi`.

| | total saving | per-commit median | run-all |
|---|---|---|---|
| before | 0.0% | 0.0% | 30 of 30 |
| after | 4.2% | 1.1% | 5 of 30 |

numpy's typing tests import mypy, so a change to one stub file selects
every type-checker test and every `.pyi` those tests reach. That is a
correct zero-miss rule and the reason the saving stays small.

## GraphQL

No public-repo measurement in this change. The selection fixture under
`tests/fixtures/select/graphql` was measured by running its own tests:
a schema field rename fails `tests/test_client.py`, and `rco tests`
selects that file (zero misses).
