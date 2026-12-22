# Concept labels, the no-ML baseline, and a first trained model (cards 1338, 1352, 1376, 1377, 1447)

Card 1338 (`the-mill/rco-concept-model`), steps 1 and 2, and card 1352
(`the-mill/rco-concept-taxonomy-v2`). The goal is a concept classifier
that suggests module boundaries (the forest) and links them to files
(the trees), including in repos that keep every file in one place. This
page is the concept set, the labelled subset, the no-ML number any model
has to beat, the first trained model (card 1376), an A/B of one change at a
time (card 1377), and the v3 taxonomy merge plus a retrain (card 1447).
step 4 (optional embeddings) is a later card.

Everything here is deterministic and offline once the corpus is fetched.
Nothing in it is part of the rco package or its runtime; it adds no
dependency.

## Files

| Path | What it is |
|---|---|
| [`concepts/taxonomy.json`](concepts/taxonomy.json) | The concept set, version 3.0.0: a superset of v2 with detection type, parent, scope, and detector_round; prefixes `sec`, `dist`, `data`, `api`; and repo-local terms |
| [`concepts/corpus.json`](concepts/corpus.json) | 26 public repos: URL, pinned commit, licence, language, layout, split |
| [`concepts/labels/`](concepts/labels/) | One file per repo: labelled module directories and files |
| [`concepts/baseline-run.json`](concepts/baseline-run.json) | Full output of the baseline run below, per concept |
| [`concepts/tfidf-features.json`](concepts/tfidf-features.json) | lowercase token bags for the 532 labelled items (no repo source is copied) |
| [`concepts/model-tfidf-lr.json`](concepts/model-tfidf-lr.json) | pinned TF-IDF plus logistic regression model (plain numbers, seed 0) |
| [`concepts/model-tfidf-lr-run.json`](concepts/model-tfidf-lr-run.json) | full scoring of that model against the `names` baseline, per concept |
| [`concepts/ab-names-scores.json`](concepts/ab-names-scores.json) | names-baseline scores for the 532 labelled items, used by the A/B hybrid |
| [`concepts/model-tfidf-lr-ab-run.json`](concepts/model-tfidf-lr-ab-run.json) | A/B run: arms A0-A3, val scores, and held-out scores for the final pick |
| [`concepts/model-tfidf-lr-ab.json`](concepts/model-tfidf-lr-ab.json) | final-pick model (A3: the #124 fit plus a val-chosen hybrid map) |
| [`../../tools/concept_baseline.py`](../../tools/concept_baseline.py) | `check`, `fetch`, `items`, `auto`, `score` (standard library only) |
| [`../../tools/concept_train.py`](../../tools/concept_train.py) | `extract`, `train`, `check` (standard library only; not part of the rco package) |
| [`../../tools/concept_ab.py`](../../tools/concept_ab.py) | `extract-names`, `run`, `check` (standard library only; not part of the rco package) |
| [`../../tools/concept_autoseed.py`](../../tools/concept_autoseed.py) | auto-seed labels for unlabelled deterministic concepts on the existing items |
| [`../../tests/test_concept_baseline.py`](../../tests/test_concept_baseline.py) | Checks the committed data and the scorer |
| [`../../tests/test_concept_train.py`](../../tests/test_concept_train.py) | checks the trainer, the pinned model, and a retrain of the same bytes |
| [`../../tests/test_concept_ab.py`](../../tests/test_concept_ab.py) | checks the A/B split, keep rule, hybrid default, and committed val numbers |

Only URLs, commits, licences, paths and labels are stored. No code from
the corpus repos is copied into rco.

## Concept set

Version 3.0.0 is a superset of v2.0.0, which was a superset of v1.0.0.
Every v1 id is unchanged, including dropped ones. The
baseline labels and `baseline-run.json` still name taxonomy version
1.0.0; they were not relabelled. New concepts start as `untrained`. A
later A/B test per concept decides what earns its tokens.

Counts by group (trained in v1, plus untrained additions):

- **layer** (11, all trained): cli, api, ui, persistence, domain, config,
  io, tests, build, util, os.
- **pattern** (22): the 10 v1 GoF patterns (factory, which covers Factory
  Method and Abstract Factory, plus adapter, observer, strategy,
  decorator, command, visitor, chain, proxy, iterator) and the other 12
  GoF patterns (builder, prototype, singleton, bridge, composite,
  facade, flyweight, interpreter, mediator, memento, state,
  template_method).
- **arch** (37): the 7 v1 styles (repository, pipeline, plugin, mvc, di,
  messaging, client_server) plus layered, hexagonal, onion, clean,
  event_sourcing, cqrs, broker, blackboard, event_driven, microservices,
  modular_monolith, monolith, soa, rest, peer_to_peer, space_based,
  serverless, lambda, kappa, saga, strangler, api_gateway, bff, sidecar,
  ambassador, service_mesh, mvp, mvvm, pac, cqrs_read_model. Pipes and
  Filters and Microkernel stay as aliases of pipeline and plugin.
- **ood** (13): the 4 v1 concepts plus encapsulation, polymorphism,
  abstraction, composition, delegation, generic, mixin, trait,
  abstract_class.
- **xcut** (13): the 9 v1 concerns plus audit, privacy,
  rate_limit_concern, feature_toggle_concern.
- **parse** (6): lexer, parser, ast, codegen, plus typecheck, optimizer.
- **net** (7): http, transport, client, server, plus rpc, websocket,
  graphql.
- **ser** (3): serialization, plus schema, migration.
- **cs** (24): data_structures, ml, plus complexity, recursion, graphs,
  automata, formal_languages, sorting, searching, hashing, trees,
  dynamic_programming, greedy, divide_and_conquer, backtracking,
  string_algorithms, computability, types, memory_management, numeric,
  probability, information_theory, distributed_algorithms, logic.
- **scm** (4): vcs, packaging, plus branching, codeowners.
- **poeaa** (46), from the poeaa catalogue (unit of work, data
  mapper, active record, the gateways, service layer, identity map, and
  the rest). repository, domain model, MVC, value object and plugin are
  aliases of the v1 ids, not new ids.
- **eip** (43): EIP highlights (channels, routers, translators,
  messages, scatter-gather, outbox, and related).
- **concur** (22): concurrency patterns (mutex, monitor, actor, reactor,
  thread_pool, and related).
- **principle** (25): SOLID, GRASP, law of demeter, composition over
  inheritance, DRY, YAGNI, KISS, tell don't ask, CQS, design by
  contract, and related.
- **uml** (25): class, sequence, state, component and deployment views,
  plus association, aggregation, composition and the other UML 2.5.1
  relations and building blocks listed in the file.
- **se** (37): testing kinds, CI and CD, refactoring, versioning,
  observability, documentation, release practices, and related.
- **ddd** (17): entity, aggregate, bounded context, domain event, and
  the other DDD building blocks. Repository and value object stay as
  aliases of the v1 ids.
- **resilience** (7): circuit_breaker, bulkhead, retry, timeout,
  rate_limit, cache_aside, idempotency_key.

Sources are SWEBOK v4, the GoF and POSA pattern books, PoEAA,
Domain-Driven Design, UML 2.5.1, the ACM CCS 2012, Enterprise
Integration Patterns, ISO/IEC 25010, the design-by-contract literature,
CLRS, the theory-of-computation texts, and the other books named on
each concept. ids are stable. A changed definition bumps the minor
version. adding concepts
bumps the minor version; this file is 2.0.0 because the schema gained
status, aliases and dropped records. A concept is never removed: mark
it dropped instead. A renamed concept keeps the old id as dropped. The
corpus and every label file name the taxonomy version they were
labelled against.

## Schema

Each concept has:

- `id` (stable, `group.name`)
- `group`
- `definition` (one line)
- `source` (book or catalogue)
- `status`: `trained`, `untrained`, or `dropped`
- `aliases` (optional list of synonyms, used for lookup)
- `names` and `imports` (lowercase hint tokens; used only when
  `status` is `trained`)

A `dropped` concept also has `dropped_reason` (one line, for example
"A/B gain near zero over N tasks"), `evidence` (a path to the
measurement), `dropped_on` (the date), and `revisit_when` (what would
bring it back). No concept is dropped in v2.0.0; the fields and the
check are in place for the later A/B tests.

## dropped concepts

A dropped concept is a deliberate decision, not a gap. It stays in the
file. future agents must not re-add a dropped id as if it had been
missed. To drop a concept, set `status` to `dropped` and fill the four
fields above; do not delete the entry. A check in
`tools/concept_baseline.py` fails if a v1 id disappears from the file
instead of being marked dropped.

## adding a concept

Before adding a concept that seems to be missing, look it up in
`taxonomy.json` by id and by aliases.

- If it is `dropped`, read `dropped_reason` and `evidence`. revive it
  only if its `revisit_when` condition has happened, and record why
  (change `status` to `untrained` or `trained`, and keep a note of the
  revival in the card or changelog).
- If it is already `trained` or `untrained`, use that id (add an alias
  if the name you had in mind was a synonym).
- If it is absent, it is a real gap: add it as `untrained`, with its
  source.

## Corpus

Twenty-six repos, pinned on 2026-11-27. Twenty-one have a clear folder
structure; five keep their code in one package directory or the repo root
and form the flat stress set. The split is by repo, never by file: 15
structured repos are train, 6 structured repos and all 5 flat ones are
held out. Licences are as GitHub reports them; all are MIT, BSD-3-Clause
or Apache-2.0. `pallets/werkzeug` replaces `celery/celery`, whose licence
GitHub reports as NOASSERTION.

| Repo | Licence | Lang | Layout | Split | Commit | Modules | Files | auto | judged | auto rejected |
|---|---|---|---|---|---|---|---|---|---|---|
| [pallets/flask](https://github.com/pallets/flask) | BSD-3-Clause | python | structured | train | `49943b5a9441` | 6 | 12 | 11 | 28 | 2 |
| [pallets/click](https://github.com/pallets/click) | BSD-3-Clause | python | structured | train | `08b803cf32ce` | 4 | 12 | 7 | 25 | 0 |
| [pallets/jinja](https://github.com/pallets/jinja) | BSD-3-Clause | python | structured | train | `5ef70112a1ff` | 2 | 12 | 5 | 29 | 0 |
| [psf/requests](https://github.com/psf/requests) | Apache-2.0 | python | structured | heldout | `3c7baaa05ab4` | 3 | 12 | 12 | 25 | 2 |
| [encode/httpx](https://github.com/encode/httpx) | BSD-3-Clause | python | structured | train | `e347fb5e93b9` | 5 | 12 | 6 | 36 | 4 |
| [encode/starlette](https://github.com/encode/starlette) | BSD-3-Clause | python | structured | heldout | `63d868e1b890` | 4 | 12 | 11 | 25 | 0 |
| [fastapi/sqlmodel](https://github.com/fastapi/sqlmodel) | MIT | python | structured | train | `8debceb2d5bf` | 8 | 12 | 7 | 35 | 0 |
| [pypa/pip](https://github.com/pypa/pip) | MIT | python | structured | train | `5b4d45102eb5` | 15 | 12 | 18 | 52 | 4 |
| [python-poetry/poetry](https://github.com/python-poetry/poetry) | MIT | python | structured | heldout | `3cc663a73852` | 15 | 12 | 18 | 54 | 3 |
| [pallets/werkzeug](https://github.com/pallets/werkzeug) | BSD-3-Clause | python | structured | train | `0f43c6ebd426` | 10 | 12 | 15 | 39 | 0 |
| [scrapy/scrapy](https://github.com/scrapy/scrapy) | BSD-3-Clause | python | structured | train | `d2052b866c35` | 15 | 12 | 13 | 53 | 2 |
| [marshmallow-code/marshmallow](https://github.com/marshmallow-code/marshmallow) | MIT | python | structured | heldout | `8dd74114b3fc` | 4 | 12 | 5 | 26 | 0 |
| [Textualize/rich](https://github.com/Textualize/rich) | MIT | python | structured | train | `3a109ccdffe5` | 4 | 12 | 6 | 24 | 1 |
| [aio-libs/aiohttp](https://github.com/aio-libs/aiohttp) | Apache-2.0 | python | structured | train | `1290e6997822` | 6 | 12 | 4 | 38 | 1 |
| [lark-parser/lark](https://github.com/lark-parser/lark) | MIT | python | structured | heldout | `9a4fb9c7458e` | 6 | 12 | 9 | 33 | 1 |
| [pytest-dev/pytest](https://github.com/pytest-dev/pytest) | MIT | python | structured | train | `6c3902cdb044` | 12 | 12 | 8 | 45 | 0 |
| [python-attrs/attrs](https://github.com/python-attrs/attrs) | MIT | python | structured | train | `af29c2a4a6f6` | 4 | 12 | 4 | 29 | 4 |
| [redis/redis-py](https://github.com/redis/redis-py) | MIT | python | structured | train | `7ec0553cdb4b` | 15 | 12 | 10 | 48 | 3 |
| [tox-dev/tox](https://github.com/tox-dev/tox) | MIT | python | structured | train | `da6036b647a1` | 15 | 12 | 13 | 50 | 6 |
| [gin-gonic/gin](https://github.com/gin-gonic/gin) | MIT | go | structured | train | `0f09c3a9b462` | 6 | 12 | 9 | 28 | 0 |
| [axios/axios](https://github.com/axios/axios) | MIT | javascript | structured | heldout | `71c87d506567` | 12 | 12 | 8 | 44 | 3 |
| [Aider-AI/aider](https://github.com/Aider-AI/aider) | Apache-2.0 | python | flat | heldout | `5dc9490bb35f` | 7 | 20 | 4 | 56 | 1 |
| [simonw/llm](https://github.com/simonw/llm) | Apache-2.0 | python | flat | heldout | `46f0461d9b1e` | 3 | 20 | 16 | 41 | 2 |
| [simonw/sqlite-utils](https://github.com/simonw/sqlite-utils) | Apache-2.0 | python | flat | heldout | `9c66bafa52ae` | 2 | 20 | 8 | 42 | 0 |
| [karpathy/nanoGPT](https://github.com/karpathy/nanoGPT) | MIT | python | flat | heldout | `3adf61e154c3` | 1 | 12 | 6 | 21 | 0 |
| [TheR1D/shell_gpt](https://github.com/TheR1D/shell_gpt) | MIT | python | flat | heldout | `a082bd5327ce` | 4 | 20 | 8 | 49 | 4 |
| total | | | | | | 188 | 344 | 241 | 975 | 43 |


`fetch` reproduces the checkouts:

```sh
python3 tools/concept_baseline.py fetch --clones /tmp/rco-concepts
python3 tools/concept_baseline.py score --clones /tmp/rco-concepts > run.json
```

## Labels

**What gets labelled.** For each repo, `items` picks the code directories
with two or more code files (Python, JavaScript, TypeScript, Go), skipping
docs, examples, vendored code, fixtures and hidden directories, up to 15
by size with at most 3 under test directories; plus a sample of 12 files
(20 in flat repos) by a hash of repo id and path, at most a quarter of
them tests. The same commit always gives the same items. 532 items:
188 modules and 344 files.

**Labels.** Each item carries one or more concept ids and a short
evidence note from its file list, docstring, top-level names or imports.
A test file gets `layer.tests` plus the concept of what it tests.

**Provenance.**

- `auto`: the concept's hint words contain the item's own directory name
  or file stem exactly (for example `cli.py` gives `layer.cli`), and the
  labeller kept it.
- `judged`: the labeller added it from the evidence.
- `auto_rejected` lists name matches the labeller removed, such as
  `llm/tools.py`, which holds LLM tools rather than build tools.

Overall: 241 auto, 975 judged, 43 auto matches rejected. One labeller
did the judging, with every held-out item read on its evidence. A human
or the Validator should spot-check a sample before step 3 trains on it.

## Baseline method

A score for every concept on every item, from three signals, and one
threshold:

1. **Names.** Path parts are split on separators and camel case. A token
   in a concept's hint words scores 1.0 for the item's own name, 0.5 for
   a file's parent directory and 0.25 for higher directories (the best one
   counts). A module also adds half the mean score of its files.
2. **Import lexicon.** Each file's imports that do not resolve inside the
   repo (Python `ast`, Go and JavaScript import lines) are matched against
   each concept's `imports` list (`sqlite3` for persistence, `argparse`
   for cli, `torch` for ml), adding 0.5 per hit.
3. **Import graph.** Imports that do resolve inside the repo make an
   undirected file graph. Two ways to use it: `graph` adds half the mean
   name score of a file's neighbours; `clusters` first drops package
   facades (`__init__.py`, `index.js`) and hubs (degree above
   max(8, 3 x median)), runs label propagation (sorted order, ties to the
   smallest label, at most 20 rounds), and adds half the mean name score
   of the file's cluster.

The weights were set by hand before any score was read. The threshold is
the one that gives the best micro F1 on the train split, from 0.25 to 2.0
in steps of 0.05, and is then applied unchanged to the held-out repos.

Micro averages count every item and concept decision together; macro
averages the per-concept F1 over concepts with held-out support.

## Results

| Configuration | Threshold | Set | Items | Micro P | Micro R | Micro F1 | Macro P | Macro R | Macro F1 |
|---|---|---|---|---|---|---|---|---|---|
| `names` | 0.3 | train | 307 | 0.681 | 0.492 | 0.571 | 0.673 | 0.404 | 0.460 |
| `names` | 0.3 | heldout_structured | 116 | 0.698 | 0.530 | 0.602 | 0.514 | 0.415 | 0.433 |
| `names` | 0.3 | heldout_flat | 109 | 0.559 | 0.434 | 0.489 | 0.491 | 0.394 | 0.387 |
| `names+imports` | 0.55 | train | 307 | 0.681 | 0.414 | 0.515 | 0.679 | 0.356 | 0.429 |
| `names+imports` | 0.55 | heldout_structured | 116 | 0.756 | 0.459 | 0.571 | 0.542 | 0.371 | 0.412 |
| `names+imports` | 0.55 | heldout_flat | 109 | 0.577 | 0.402 | 0.474 | 0.487 | 0.412 | 0.411 |
| `names+imports+graph` | 0.6 | train | 307 | 0.651 | 0.447 | 0.530 | 0.661 | 0.384 | 0.441 |
| `names+imports+graph` | 0.6 | heldout_structured | 116 | 0.689 | 0.493 | 0.575 | 0.522 | 0.392 | 0.417 |
| `names+imports+graph` | 0.6 | heldout_flat | 109 | 0.516 | 0.450 | 0.481 | 0.442 | 0.433 | 0.402 |
| `names+imports+clusters` | 0.55 | train | 307 | 0.655 | 0.442 | 0.527 | 0.653 | 0.375 | 0.435 |
| `names+imports+clusters` | 0.55 | heldout_structured | 116 | 0.693 | 0.493 | 0.576 | 0.515 | 0.395 | 0.414 |
| `names+imports+clusters` | 0.55 | heldout_flat | 109 | 0.530 | 0.422 | 0.470 | 0.443 | 0.418 | 0.395 |

Two runs on two separate fetches produced byte-identical output
(sha256 `b0c68eb0c1f6...`).

**The number to beat is `names` on held out: micro F1 0.602 on structured
repos and 0.489 on flat ones; macro F1 0.433 and 0.387.** Imports and the
graph did not help: the import lexicon raised precision on structured
repos (0.698 to 0.756) but cost more recall than it gained, and neither
graph signal beat names alone on train, so neither is the baseline.

### TF-IDF plus logistic regression (card 1376)

A deterministic model, standard library only: TF-IDF over paths,
identifiers, imports and docstring first lines, then one-versus-rest
L2 logistic regression (full-batch gradient descent, no shuffle, seed
0). The threshold is picked on train micro F1. Nothing here is imported
by the rco package; scikit-learn is not a dependency. To rebuild the
token file, fetch the pinned corpus and run:

```
python3 tools/concept_baseline.py fetch --clones CLONES
python3 tools/concept_train.py extract --clones CLONES
python3 tools/concept_train.py train
python3 tools/concept_train.py check
```

`check` retrains from the committed feature file and requires the model
bytes to match. two trains from the same features produced
byte-identical output (sha256 `3b70fcde45d8...`).

| Configuration | Threshold | Set | Items | Micro P | Micro R | Micro F1 | Macro P | Macro R | Macro F1 |
|---|---|---|---|---|---|---|---|---|---|
| `tfidf-ovr-lr` | 0.5 | train | 307 | 0.699 | 0.950 | 0.805 | 0.706 | 0.968 | 0.804 |
| `tfidf-ovr-lr` | 0.5 | heldout_structured | 116 | 0.607 | 0.326 | 0.424 | 0.287 | 0.187 | 0.214 |
| `tfidf-ovr-lr` | 0.5 | heldout_flat | 109 | 0.606 | 0.239 | 0.343 | 0.179 | 0.152 | 0.142 |

The model does not beat `names`. Held-out structured micro F1 is 0.424
against 0.602, and flat is 0.343 against 0.489. It fits the train set
well (micro F1 0.805, recall 0.950) and then loses recall on held-out
items, which is overfitting. Because it loses overall, no concept is
marked dropped: a first weak model should not drop labels that the
names baseline already uses well. Untrained concepts stay untrained.
Three v1 concepts have no labels at all (`arch.di`, `arch.messaging`,
`pattern.iterator`) and three more have no train positives
(`arch.client_server`, `arch.repository`, `cs.ml`), so they have no
weights and are always predicted negative.

On held-out structured data, five labelled concepts beat `names` on F1:
`layer.build`, `layer.config`, `layer.tests`, `net.server` and
`ood.value_object`. The rest do not, including several where names is
already strong (`layer.io`, `parse.parser`, `scm.packaging`,
`xcut.compat`).

### Per concept, `tfidf-ovr-lr` against `names`, held out

Support is the number of held-out items whose gold labels include the
concept. "beat?" is yes when the model's F1 is strictly higher.

| Concept | struct support | model F1 | names F1 | beat? | flat support | model F1 | names F1 | beat? |
|---|---:|---:|---:|---|---:|---:|---:|---|
| `arch.client_server` | 1 | 0.000 | 0.667 | no | - | - | - | - |
| `arch.mvc` | 2 | 0.000 | 0.000 | no | 0 | 0.000 | 0.000 | no |
| `arch.plugin` | 2 | 0.400 | 0.667 | no | 14 | 0.000 | 0.600 | no |
| `arch.repository` | 3 | 0.000 | 0.667 | no | - | - | - | - |
| `cs.data_structures` | 5 | 0.000 | 0.250 | no | 0 | 0.000 | 0.000 | no |
| `cs.ml` | 0 | 0.000 | 0.000 | no | 43 | 0.000 | 0.543 | no |
| `layer.api` | 10 | 0.316 | 0.429 | no | 5 | 0.308 | 0.000 | yes |
| `layer.build` | 6 | 0.727 | 0.615 | yes | 6 | 0.714 | 0.615 | yes |
| `layer.cli` | 13 | 0.545 | 0.632 | no | 23 | 0.387 | 0.387 | no |
| `layer.config` | 5 | 0.750 | 0.615 | yes | 15 | 0.750 | 0.621 | yes |
| `layer.domain` | 5 | 0.571 | 0.667 | no | 3 | 0.000 | 0.571 | no |
| `layer.io` | 4 | 0.000 | 0.857 | no | 5 | 0.000 | 0.333 | no |
| `layer.os` | 4 | 0.667 | 0.800 | no | 7 | 0.000 | 0.444 | no |
| `layer.persistence` | 0 | 0.000 | 0.000 | no | 22 | 0.000 | 0.412 | no |
| `layer.tests` | 32 | 1.000 | 0.984 | yes | 31 | 0.984 | 1.000 | no |
| `layer.ui` | 0 | 0.000 | 0.000 | no | 5 | 0.364 | 0.000 | yes |
| `layer.util` | 11 | 0.500 | 0.524 | no | 5 | 0.286 | 0.476 | no |
| `net.client` | 7 | 0.000 | 0.364 | no | 7 | 0.000 | 0.154 | no |
| `net.http` | 32 | 0.400 | 0.583 | no | 4 | 0.000 | 0.000 | no |
| `net.server` | 3 | 0.500 | 0.000 | yes | 0 | 0.000 | 0.000 | no |
| `net.transport` | 1 | 0.000 | 0.000 | no | - | - | - | - |
| `ood.inheritance` | 1 | 0.000 | 0.000 | no | 7 | 0.000 | 0.250 | no |
| `ood.interface` | 4 | 0.154 | 0.333 | no | 4 | 0.182 | 0.000 | yes |
| `ood.value_object` | 8 | 0.364 | 0.200 | yes | 1 | 0.500 | 0.000 | yes |
| `parse.ast` | 4 | 0.000 | 0.571 | no | - | - | - | - |
| `parse.codegen` | 3 | 0.000 | 0.000 | no | 1 | 0.000 | 0.000 | no |
| `parse.lexer` | 1 | 0.000 | 0.000 | no | 1 | 0.000 | 0.000 | no |
| `parse.parser` | 11 | 0.250 | 0.778 | no | 1 | 0.000 | 1.000 | no |
| `pattern.adapter` | 2 | 0.000 | 1.000 | no | - | - | - | - |
| `pattern.chain` | 7 | 0.600 | 0.923 | no | 2 | 0.000 | 0.571 | no |
| `pattern.command` | 8 | 0.769 | 0.857 | no | 3 | 0.000 | 0.200 | no |
| `pattern.decorator` | 1 | 0.000 | 0.000 | no | - | - | - | - |
| `pattern.factory` | 3 | 0.000 | 0.000 | no | 2 | 0.000 | 0.000 | no |
| `pattern.observer` | 1 | 0.000 | 1.000 | no | 2 | 0.000 | 1.000 | no |
| `pattern.strategy` | 2 | 0.000 | 0.000 | no | 9 | 0.200 | 0.000 | yes |
| `pattern.visitor` | 2 | 0.000 | 0.000 | no | - | - | - | - |
| `scm.packaging` | 16 | 0.000 | 0.615 | no | 1 | 0.000 | 0.667 | no |
| `scm.vcs` | 1 | 0.000 | 0.000 | no | 1 | 0.000 | 0.000 | no |
| `ser.serialization` | 15 | 0.000 | 0.235 | no | 9 | 0.143 | 0.182 | no |
| `xcut.auth` | 4 | 0.000 | 0.571 | no | 0 | 0.000 | 0.000 | no |
| `xcut.caching` | 5 | 0.000 | 0.000 | no | 2 | 0.000 | 0.667 | no |
| `xcut.compat` | 5 | 0.000 | 0.889 | no | - | - | - | - |
| `xcut.concurrency` | 4 | 0.000 | 0.571 | no | 3 | 0.000 | 0.000 | no |
| `xcut.errors` | 9 | 0.667 | 0.941 | no | 2 | 0.000 | 0.667 | no |
| `xcut.i18n` | 1 | 0.000 | 0.000 | no | 0 | 0.000 | 0.000 | no |
| `xcut.logging` | 1 | 0.000 | 0.000 | no | 3 | 0.000 | 0.800 | no |
| `xcut.validation` | 5 | 0.222 | 0.250 | no | 2 | 0.000 | 1.000 | no |

### Per concept, `names`, held out

Support is the number of held-out items whose gold labels include the
concept.

| Concept | Structured P | R | F1 | support | Flat P | R | F1 | support |
|---|---|---|---|---|---|---|---|---|
| `layer.cli` | 1.00 | 0.46 | 0.63 | 13 | 0.75 | 0.26 | 0.39 | 23 |
| `layer.api` | 0.75 | 0.30 | 0.43 | 10 | 0.00 | 0.00 | 0.00 | 5 |
| `layer.ui` | 0.00 | 0.00 | 0.00 | 0 | 0.00 | 0.00 | 0.00 | 5 |
| `layer.persistence` | 0.00 | 0.00 | 0.00 | 0 | 0.58 | 0.32 | 0.41 | 22 |
| `layer.domain` | 0.75 | 0.60 | 0.67 | 5 | 0.50 | 0.67 | 0.57 | 3 |
| `layer.config` | 0.50 | 0.80 | 0.61 | 5 | 0.64 | 0.60 | 0.62 | 15 |
| `layer.io` | 1.00 | 0.75 | 0.86 | 4 | 1.00 | 0.20 | 0.33 | 5 |
| `layer.tests` | 1.00 | 0.97 | 0.98 | 32 | 1.00 | 1.00 | 1.00 | 31 |
| `layer.build` | 0.57 | 0.67 | 0.61 | 6 | 0.57 | 0.67 | 0.61 | 6 |
| `layer.util` | 0.35 | 1.00 | 0.52 | 11 | 0.31 | 1.00 | 0.48 | 5 |
| `layer.os` | 0.67 | 1.00 | 0.80 | 4 | 1.00 | 0.29 | 0.44 | 7 |
| `pattern.factory` | 0.00 | 0.00 | 0.00 | 3 | 0.00 | 0.00 | 0.00 | 2 |
| `pattern.adapter` | 1.00 | 1.00 | 1.00 | 2 | - | - | - | 0 |
| `pattern.observer` | 1.00 | 1.00 | 1.00 | 1 | 1.00 | 1.00 | 1.00 | 2 |
| `pattern.strategy` | 0.00 | 0.00 | 0.00 | 2 | 0.00 | 0.00 | 0.00 | 9 |
| `pattern.decorator` | 0.00 | 0.00 | 0.00 | 1 | - | - | - | 0 |
| `pattern.command` | 1.00 | 0.75 | 0.86 | 8 | 0.14 | 0.33 | 0.20 | 3 |
| `pattern.visitor` | 0.00 | 0.00 | 0.00 | 2 | - | - | - | 0 |
| `pattern.chain` | 1.00 | 0.86 | 0.92 | 7 | 0.40 | 1.00 | 0.57 | 2 |
| `arch.repository` | 0.67 | 0.67 | 0.67 | 3 | - | - | - | 0 |
| `arch.plugin` | 1.00 | 0.50 | 0.67 | 2 | 1.00 | 0.43 | 0.60 | 14 |
| `arch.mvc` | 0.00 | 0.00 | 0.00 | 2 | 0.00 | 0.00 | 0.00 | 0 |
| `arch.messaging` | 0.00 | 0.00 | 0.00 | 0 | - | - | - | 0 |
| `arch.client_server` | 0.50 | 1.00 | 0.67 | 1 | - | - | - | 0 |
| `ood.interface` | 0.50 | 0.25 | 0.33 | 4 | 0.00 | 0.00 | 0.00 | 4 |
| `ood.value_object` | 0.50 | 0.12 | 0.20 | 8 | 0.00 | 0.00 | 0.00 | 1 |
| `ood.inheritance` | 0.00 | 0.00 | 0.00 | 1 | 1.00 | 0.14 | 0.25 | 7 |
| `xcut.auth` | 0.67 | 0.50 | 0.57 | 4 | 0.00 | 0.00 | 0.00 | 0 |
| `xcut.logging` | 0.00 | 0.00 | 0.00 | 1 | 1.00 | 0.67 | 0.80 | 3 |
| `xcut.errors` | 1.00 | 0.89 | 0.94 | 9 | 1.00 | 0.50 | 0.67 | 2 |
| `xcut.concurrency` | 0.67 | 0.50 | 0.57 | 4 | 0.00 | 0.00 | 0.00 | 3 |
| `xcut.caching` | 0.00 | 0.00 | 0.00 | 5 | 1.00 | 0.50 | 0.67 | 2 |
| `xcut.validation` | 0.33 | 0.20 | 0.25 | 5 | 1.00 | 1.00 | 1.00 | 2 |
| `xcut.compat` | 1.00 | 0.80 | 0.89 | 5 | - | - | - | 0 |
| `xcut.i18n` | 0.00 | 0.00 | 0.00 | 1 | - | - | - | 0 |
| `parse.lexer` | 0.00 | 0.00 | 0.00 | 1 | 0.00 | 0.00 | 0.00 | 1 |
| `parse.parser` | 1.00 | 0.64 | 0.78 | 11 | 1.00 | 1.00 | 1.00 | 1 |
| `parse.ast` | 0.67 | 0.50 | 0.57 | 4 | - | - | - | 0 |
| `parse.codegen` | 0.00 | 0.00 | 0.00 | 3 | 0.00 | 0.00 | 0.00 | 1 |
| `net.http` | 0.88 | 0.44 | 0.58 | 32 | 0.00 | 0.00 | 0.00 | 4 |
| `net.transport` | 0.00 | 0.00 | 0.00 | 1 | - | - | - | 0 |
| `net.client` | 0.50 | 0.29 | 0.36 | 7 | 0.10 | 0.29 | 0.15 | 7 |
| `net.server` | 0.00 | 0.00 | 0.00 | 3 | 0.00 | 0.00 | 0.00 | 0 |
| `ser.serialization` | 1.00 | 0.13 | 0.23 | 15 | 0.50 | 0.11 | 0.18 | 9 |
| `cs.data_structures` | 0.33 | 0.20 | 0.25 | 5 | - | - | - | 0 |
| `cs.ml` | 0.00 | 0.00 | 0.00 | 0 | 0.70 | 0.44 | 0.54 | 43 |
| `scm.vcs` | 0.00 | 0.00 | 0.00 | 1 | 0.00 | 0.00 | 0.00 | 1 |
| `scm.packaging` | 0.80 | 0.50 | 0.61 | 16 | 0.50 | 1.00 | 0.67 | 1 |

### The forest: import clusters against folders

Folder purity is, over files in clusters of two or more, the share that
sit in their cluster's most common directory. On the raw graph, label
propagation collapses most repos into one or two clusters, because package
facades and a few hub files connect everything. Pruning them gives more,
smaller clusters, but purity stays mostly under 0.6, partly because
tests import across folders by design.

| Repo | Layout | Split | Files | Folders | Clusters raw | Purity raw | Clusters pruned | Clustered share pruned | Purity pruned |
|---|---|---|---|---|---|---|---|---|---|
| aider | flat | heldout | 152 | 12 | 2 | 0.34 | 24 | 0.59 | 0.69 |
| aiohttp | structured | train | 148 | 11 | 1 | 0.55 | 7 | 0.45 | 0.58 |
| attrs | structured | train | 56 | 4 | 1 | 0.56 | 9 | 0.52 | 0.69 |
| axios | structured | heldout | 266 | 34 | 9 | 0.31 | 34 | 0.43 | 0.51 |
| click | structured | train | 76 | 6 | 2 | 0.33 | 4 | 0.35 | 0.59 |
| flask | structured | train | 65 | 14 | 1 | 0.38 | 4 | 0.43 | 0.54 |
| gin | structured | train | 98 | 7 | 3 | 0.77 | 3 | 0.20 | 0.50 |
| httpx | structured | train | 60 | 5 | 2 | 0.33 | 5 | 0.40 | 0.83 |
| jinja | structured | train | 50 | 4 | 1 | 0.54 | 6 | 0.66 | 0.67 |
| lark | structured | heldout | 53 | 7 | 1 | 0.35 | 3 | 0.77 | 0.37 |
| llm | flat | heldout | 59 | 3 | 1 | 0.68 | 5 | 0.37 | 0.64 |
| marshmallow | structured | heldout | 34 | 5 | 1 | 0.47 | 3 | 0.62 | 0.57 |
| nanogpt | flat | heldout | 12 | 2 | 1 | 1.00 | 1 | 0.33 | 1.00 |
| pip | structured | train | 338 | 31 | 2 | 0.22 | 39 | 0.58 | 0.47 |
| poetry | structured | heldout | 375 | 69 | 8 | 0.13 | 38 | 0.58 | 0.40 |
| pytest | structured | train | 220 | 39 | 2 | 0.34 | 13 | 0.39 | 0.47 |
| redis-py | structured | train | 319 | 30 | 2 | 0.18 | 27 | 0.67 | 0.37 |
| requests | structured | heldout | 35 | 4 | 2 | 0.67 | 5 | 0.43 | 0.80 |
| rich | structured | train | 172 | 4 | 5 | 0.59 | 25 | 0.44 | 0.60 |
| scrapy | structured | train | 545 | 47 | 2 | 0.34 | 63 | 0.52 | 0.48 |
| shell-gpt | flat | heldout | 28 | 6 | 1 | 0.50 | 1 | 0.71 | 0.45 |
| sqlite-utils | flat | heldout | 64 | 2 | 2 | 0.83 | 3 | 0.12 | 0.62 |
| sqlmodel | structured | train | 186 | 50 | 6 | 0.29 | 7 | 0.10 | 0.58 |
| starlette | structured | heldout | 71 | 4 | 2 | 0.33 | 6 | 0.82 | 0.40 |
| tox | structured | train | 269 | 50 | 2 | 0.07 | 26 | 0.44 | 0.44 |
| werkzeug | structured | train | 89 | 12 | 4 | 0.32 | 12 | 0.55 | 0.45 |

## Limits

- **One labeller.** Judged labels come from one reading of names,
  docstrings and imports, not from running the code. Pattern concepts
  (strategy, visitor, observer) are the least certain. They need a
  spot-check before training.
- **Names feed both labels and the baseline.** `auto` labels come from
  name matches, so the names signal is favoured where they agree. The
  run file also reports items with at least one judged label
  (`*_judged_items`); names-only F1 drops there to 0.583 (structured)
  and 0.466 (flat).
- **Small held-out sets.** 116 and 109 items; many concepts have under 5
  held-out examples, so per-concept numbers move a lot with one label.
- **Go and JavaScript are thin.** One repo each. Go files in the repo
  root are not a module (`gin`), and JavaScript resolves only relative
  imports.
- **The flat set is flat by layout, not proven vibe-coded.** It is five
  real projects that put most modules in one directory.
- **Plain label propagation is a weak clusterer here.** Better module
  boundaries (weighted edges, directionality, community detection) are
  later work, measured against the purity table above.
- **The first trained model overfits.** train micro F1 is 0.805 with
  recall 0.950; held-out structured recall is 0.326; the hyperparameters were fixed in advance (L2 1.0, 120 epochs,
  step 0.8, min df 2) and were not searched on held-out scores. a later
  card can try stronger regularisation or a nested train split before
  any concept is dropped.


### A/B test, one change at a time (card 1377), retrained on v3 (card 1447)

A validation split is carved from the official train repos only: the
sorted train repo ids whose index `% 5 == 4` (`gin`, `redis-py`,
`werkzeug`; 67 items), leaving 240 inner-train items. Hyperparameters
and keep/drop-arm decisions use this split only. Held-out is scored
only for the final pick. A concept is rare when it has at most 5
positives on the inner train split (16 rare, 33 common). Nothing is
dropped.

Arms, in order, each compared to the best so far on validation micro
F1, then macro F1. A losing change is not stacked; later arms still
try on top of the current best.

```
python3 tools/concept_ab.py extract-names --clones CLONES
python3 tools/concept_ab.py run
python3 tools/concept_ab.py check
```

`check` locks the accuracy numbers, choices and model bytes, not the
wall-clock times. Times below were measured with 20 timed passes over
the 307 official train items on a CPU host.

| arm | val micro | val macro | rare F1 | common F1 | predict ms/file | model bytes | kept? |
|---|---:|---:|---:|---:|---:|---:|---|
| A0 (#124 as is) | 0.331 | 0.120 | 0.077 | 0.366 | 1.12 | 724135 | yes (start) |
| A1 (+ L2 grid on val) | 0.331 | 0.120 | 0.077 | 0.366 | 1.05 | 724135 | no |
| A2 (+ inverse-frequency weights) | 0.164 | 0.011 | 0.000 | 0.187 | 1.10 | 724017 | no |
| A3 (+ model-or-names hybrid) | 0.613 | 0.517 | 0.571 | 0.609 | 1.05 | 725727 | yes |

A1 tried L2 in `{1, 3, 10, 30, 100}`. L2 1.0 stayed best, so A1 was not
kept. A2's inverse frequency weights also lost to A0, including on rare
concepts. A3 keeps the A0 model and, for each concept, uses the model
only if it beat `names` on the validation split (ties go to `names`).
It chose the model for `net.client`, `net.http` and `xcut.auth` (3 of
52) and `names` for the rest. a concept with no val decision defaults
to `names`. The final A3 model file is 925692 bytes after the refit on
all 307 official train items.

The final pick is A3, refit on all 307 official train items with the
A0 hyperparameters and the frozen val choices. Held-out, compared
with `names`:

| set | hybrid micro F1 | names micro F1 | hybrid macro F1 | names macro F1 | beats micro? |
|---|---:|---:|---:|---:|---|
| heldout_structured | 0.579 | 0.601 | 0.433 | 0.455 | no |
| heldout_flat | 0.508 | 0.498 | 0.408 | 0.412 | yes |

Structured micro F1 (0.579) is closer to `names` (0.601) than the
retrained #124 model (0.422), but it does not beat it. Flat micro F1
beats `names` (0.508 vs 0.498). Flat macro F1 does not (0.408 vs
0.412). Nothing is dropped. The `names` figures here are from the
v3 label set after auto-seed (they were 0.602 / 0.489 micro and
0.433 / 0.387 macro on the v1 labels).

### Retrain on taxonomy v3.0.0 (card 1447)

Taxonomy v3.0.0 merges the v2 list with the card 1447 seed, Scout
additions (prefixes `sec`, `dist`, `data`, `api`), and repo-local
terms. 522 ids in all: 58 trained, 461 untrained, 3 dropped
(`xcut.auth` split into `xcut.authn` and `xcut.authz`;
`xcut.rate_limit_concern` and `xcut.feature_toggle_concern` marked as
duplicates). Auto-seed added 8 `auto` labels on 5 previously
unlabelled deterministic concepts (`se.test_fixture` 3,
`se.microbenchmark` 2, `api.conditional_request` 1, `se.metrics` 1,
`se.release` 1). Original judged labels were left as they were.

The `names` baseline, retrained threshold and all, on this label set:

| Configuration | Threshold | Set | Items | Micro P | Micro R | Micro F1 | Macro P | Macro R | Macro F1 |
|---|---|---|---|---|---|---|---|---|---|
| `names` | 0.3 | train | 307 | 0.685 | 0.492 | 0.573 | 0.694 | 0.451 | 0.497 |
| `names` | 0.3 | heldout_structured | 116 | 0.701 | 0.526 | 0.601 | 0.532 | 0.440 | 0.455 |
| `names` | 0.3 | heldout_flat | 109 | 0.575 | 0.439 | 0.498 | 0.506 | 0.428 | 0.412 |

The headline `names` micro F1 on structured held-out is 0.601 (it was
0.602 on the v1 label set).

TF-IDF plus logistic regression, same trainer, 52 concepts with train
weights, threshold 0.5:

| Configuration | Threshold | Set | Items | Micro P | Micro R | Micro F1 | Macro P | Macro R | Macro F1 |
|---|---|---|---|---|---|---|---|---|---|
| `tfidf-ovr-lr` | 0.5 | train | 307 | 0.698 | 0.950 | 0.805 | 0.706 | 0.970 | 0.803 |
| `tfidf-ovr-lr` | 0.5 | heldout_structured | 116 | 0.607 | 0.324 | 0.422 | 0.274 | 0.179 | 0.204 |
| `tfidf-ovr-lr` | 0.5 | heldout_flat | 109 | 0.606 | 0.237 | 0.341 | 0.170 | 0.144 | 0.134 |

The model still does not beat `names` on held-out structured data
(0.422 against 0.601). Nothing is dropped.

### Card 1482 step 0a: xcut.auth relabelled to xcut.authn

Nine label assignments still used the dropped id `xcut.auth`. They
were changed to `xcut.authn`. Each assignment kept its provenance
(`auto` or `judged`). `xcut.authz` still has no labels. The taxonomy
records were not edited: `xcut.authn` and `xcut.authz` stay
`untrained`, and `xcut.auth` stays `dropped`.

The official `names` score (trained concepts only, threshold 0.3) is
unchanged. A `concept_baseline.py score` run before the relabel and a
run after it were byte-identical (sha256
`eb9b41553f0b...`):

| Configuration | Threshold | Set | Items | Micro P | Micro R | Micro F1 | Macro P | Macro R | Macro F1 |
|---|---|---|---|---|---|---|---|---|---|
| `names` | 0.3 | train | 307 | 0.685 | 0.492 | 0.573 | 0.694 | 0.451 | 0.497 |
| `names` | 0.3 | heldout_structured | 116 | 0.701 | 0.526 | 0.601 | 0.532 | 0.440 | 0.455 |
| `names` | 0.3 | heldout_flat | 109 | 0.575 | 0.439 | 0.498 | 0.506 | 0.428 | 0.412 |

`xcut.authn` and `xcut.authz` are untrained, so they are not in that
official score. The same `names` scores at threshold 0.3, with those
two ids added to the evaluated set, give:

| Concept | Set | P | R | F1 | support | tp | fp | fn |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `xcut.authn` | train | 0.000 | 0.000 | 0.000 | 5 | 0 | 0 | 5 |
| `xcut.authn` | heldout_structured | 0.000 | 0.000 | 0.000 | 4 | 0 | 0 | 4 |
| `xcut.authn` | heldout_flat | - | - | - | 0 | 0 | 0 | 0 |
| `xcut.authz` | train | - | - | - | 0 | 0 | 0 | 0 |
| `xcut.authz` | heldout_structured | - | - | - | 0 | 0 | 0 | 0 |
| `xcut.authz` | heldout_flat | - | - | - | 0 | 0 | 0 | 0 |

Before the relabel, the same extra evaluation put those nine gold
labels on `xcut.auth` (fn 5 on train, 4 on heldout_structured, none on
heldout_flat) and had no support on `xcut.authn`. The scorer predicted
neither id at this threshold (0 predictions). Train gold: httpx, pip,
redis-py, scrapy, werkzeug. Held-out structured gold: poetry, requests
(two items), starlette.

## Next

The first trained model (card 1376) does not beat `names`. Follow-ups:

- A regularisation or solver pass, with hyperparameters chosen on a
  nested cut of the train split, not on held-out scores. A pinned
  scikit-learn solver can be proposed as a training-only extra if a
  stronger optimiser is wanted; it is not a runtime dependency.
- Drop a labelled concept only after a model beats `names` overall, or
  after an A/B test that shows token value despite a lower F1.
- Step 4 (its own card): optional embeddings, if the linear model still
  cannot beat `names`.

### Code-shape features and soft-gated embedding hybrid (cards 1482, 1483)

Two stdlib-only tools extend the offline classifier harness without adding
any runtime dependency to `src/rco`:

- `tools/concept_shape.py` (card 1483): extracts deterministic code-shape
  signals from Python, Go, and JS/TS files (stdlib/package imports, Python
  AST base classes, decorators, async/visitor/exception/ABC/dataclass/route/
  fixture/cache/CLI/validator/test/benchmark flags, and structural path
  roles). It prints compact Markdown by default (`--format md`) or JSON
  (`--format json`).
- `tools/concept_ab.py score-hybrid` (card 1482): evaluates any external
  model probability table under the frozen `#98` split (`val`-only gate
  selection on `gin`, `redis-py`, `werkzeug`; single frozen evaluation on
  `heldout_structured` and `heldout_flat`), with three gating modes:
  - `soft-gate` (S6): per-concept 2-feature blend
    `alpha * sigmoid(8 * (model - th)) + (1 - alpha) * sigmoid(8 * (names - 0.3))`
    with `min_sup` guard and ties breaking toward `names` (`alpha = 0.0`).
  - `or-union` (S8): keeps `names >= 0.3` intact and adds high-confidence
    model predictions only when validation support and F1 gain clear their
    thresholds.
  - `switch` (A3): all-or-nothing per-concept choice.
  Repo-clustered paired bootstrap 95% confidence intervals vs `names` are
  reported alongside micro and macro F1, defaulting to compact Markdown
  (`--format md`) with `--format json` available.

#### Frozen embedding hybrid benchmark (curated v2 silver corpus)

A curated v2 silver corpus (38 public repos, 2,500 items, zero overlap with
any `#98` repo or any val/held-out GitHub org; `0.872` micro precision on
the 240-item inner-train audit) was used to train linear probes on frozen
`bge-small-en-v1.5` embeddings and evaluate full fine-tuning on a GPU
workstation under the exact frozen `#98` protocol:

| arm | val micro / macro | hs micro / macro | hs 95% ci vs names | hf micro / macro | hf 95% ci vs names |
|---|---|---|---|---|---|
| names (baseline) | 0.579 / 0.483 | 0.601 / 0.445 | [+0.000, +0.000] | 0.498 / 0.412 | [+0.000, +0.000] |
| A3 (tfidf + switch) | 0.613 / 0.517 | 0.579 / 0.433 | - | 0.508 / 0.408 | - |
| S6 (frozen bge-small + v2 silver + soft gate) | 0.652 / 0.560 | 0.624 / 0.455 | [+0.001, +0.050] | 0.509 / 0.408 | [+0.000, +0.032] |
| S8 (frozen bge-small + v2 silver + or-union) | 0.652 / 0.554 | 0.620 / 0.468 | [+0.008, +0.031] | 0.497 / 0.412 | [-0.003, +0.000] |
| fine-tuned bge-small + S6 (GPU workstation) | - | 0.619 / 0.461 | - | 0.501 / 0.429 | - |

Why S6 beat all-or-nothing switching: replacing `names` outright on small
validation wins caused held-out flat regressions (`0.488` vs `0.498`),
whereas 2-feature soft gating keeps sharp lexical concepts anchored to
`names` while letting `bge-small` recover conceptual misses on both
`heldout_structured` (+0.023 micro, strictly positive 95% CI) and
`heldout_flat` (+0.011 micro). Full fine-tuning of `bge-small-en-v1.5`
(2,807 rows, 160.1 s train, 134.3 MB, 1.39 ms/file; standalone `0.564 / 0.303`
HS, `0.448 / 0.230` HF) did not beat frozen `bge-small` + S6, so frozen
`bge-small` + S6 stays the best arm.
