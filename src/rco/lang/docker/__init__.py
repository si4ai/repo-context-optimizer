"""Docker: Dockerfiles and Compose files (parse.py, extract.py, edges.py, env.py). The LANGUAGE spec is in rco.registry.

Files are picked by name, not suffix: `Dockerfile`, `Dockerfile.*`,
`Dockerfile-*`, `*.Dockerfile`, `*.dockerfile`, `Containerfile`,
`Containerfile.*`, and the Compose names `compose.yaml`, `compose.yml`,
`compose.*.yaml`, `compose.*.yml` and `docker-compose*.yml` / `.yaml`.

Edges: a Dockerfile's `COPY` and `ADD` sources (not `--from`, not a URL)
resolved in its build context: each context a Compose file gives it, then
its own directory, then the repo root; the first that holds the source
wins. A directory source links every file under it; the context root itself
(`COPY . .`) links nothing. A Compose file links each service's
Dockerfile (`build`, `build.context`, `build.dockerfile`), its `env_file`
files, and the Compose files it names in `include` and `extends.file`.
FROM a stage and `COPY --from=stage` stay inside one file, so they are in
the Tree (a stage's `base`, a copy's `from`), not the Forest.

Tests: a Dockerfile or Compose file has no test files of its own. A change
to one selects every test when the repo's CI config, top-level Makefile or
a test file uses containers (rco.registry `ci_infra`); otherwise the tests
that reach it by import or name it by path (rco.ci.affected).

Environment: `probe:docker` (env.py) keys a pass record on every base image
the tree's Dockerfiles and Compose files name, when the tests run in a
container.
"""
