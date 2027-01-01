"""rco.toml settings for running rco: the store backend and test selection.

Read from rco.toml at the top of the working tree, because these settings
are about this checkout (where its store lives), not about a commit. Module
rules (`[[module]]`) in the same file are read from git at each SHA instead
(rco.core.modules), so they never change what a commit's Tree or Forest is.

    backend = "sqlite"          # or the name of an rco.backends entry point
    [store]
    path = ".rco/rco.db"        # sqlite only; relative to the working tree top
    [tests]
    ignore = ["docs/**"]        # added to every `rco tests --ignore`
    cautious = false            # true: every `rco tests` widens where unsure (--cautious)
    os_smoke = ["tests/test_cli.py"] # test files (globs) that `rco tests --os windows|macos` always keeps
    [[tests.fingerprint]]       # shared code whose output a command can hash (rco.ci.fingerprint)
    paths = ["src/app/engine.py"]                   # the shared code (globs)
    command = ["python", "ci/engine_fingerprint.py"]  # prints {"key": "hash", ...}
    own = ["tests/test_engine.py"]                  # its own tests, always kept
    entry = ["scan"]                                # optional: what the command runs
    [tests.env]                 # what a pass record is keyed on besides the tree (rco.ci.env)
    add = ["env:MY_FLAG"]       # components added to the defaults
    components = ["os", ...]    # or: the whole list, replacing the defaults

A missing file means the defaults. A file that is not valid TOML is noted
on stderr and ignored, like a bad module rule. A setting with the wrong
type, or a backend that does not exist, is a usage error (exit 2), because
it names something rco cannot do.

Adapters: an installed distribution that registers an entry point in the
group `rco.backends` adds a backend by that name. The entry point is a
callable `factory(repo: Path, options: dict) -> Store`; options is the
`[store]` table. `rco.store.conformance.run_all` is the check an adapter
runs against itself.
"""
from __future__ import annotations

import subprocess
import tomllib
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any, Mapping

from rco.core import textio
from rco.core.filters import FilterConfig, merge_filter_configs, parse_filter_table
from rco.core.output import UsageError

CONFIG_FILE = "rco.toml"
ENTRY_POINT_GROUP = "rco.backends"
DEFAULT_DB = ".rco/rco.db"
# Names reserved for backends not shipped yet: open_store refuses them
# before it loads any rco.backends entry point, so an rco.toml naming one
# gets a clear "not shipped" error, and an adapter registered under a
# reserved name never loads. When a reserved backend ships, remove its
# name here in the same change (or register it under a name not listed
# here). tests/test_config.py checks pyproject.toml registers no reserved
# name.
NOT_SHIPPED = {"mill": "the mill backend extra", "mcp": "the MCP backend"}


@dataclass(frozen=True)
class Config:
    backend: str = "sqlite"
    store: Mapping[str, Any] = field(default_factory=dict)
    tests_ignore: tuple[str, ...] = ()
    top: Path | None = None
    env_components: tuple[str, ...] | None = None  # [tests.env] components: None keeps the defaults
    env_add: tuple[str, ...] = ()  # [tests.env] add
    tests_cautious: bool = False  # [tests] cautious
    tests_fingerprints: tuple["Fingerprint", ...] = ()  # [[tests.fingerprint]]
    docs_ignore: tuple[str, ...] = ()  # [docs] ignore
    tests_os_smoke: tuple[str, ...] = ()  # [tests] os_smoke
    tests_readers: tuple["Readers", ...] = ()  # [[tests.readers]]
    filters: FilterConfig = field(default_factory=FilterConfig)  # [filters]
    concepts: FilterConfig = field(default_factory=FilterConfig)  # [concepts] (inherits [filters])
    max_tokens: int | None = None  # [output] max_tokens; None means no ceiling


@dataclass(frozen=True)
class Fingerprint:
    """[[tests.fingerprint]]: see rco.ci.fingerprint."""
    paths: tuple[str, ...]
    command: tuple[str, ...]
    own: tuple[str, ...] = ()
    entry: tuple[str, ...] = ()


@dataclass(frozen=True)
class Readers:
    """[[tests.readers]]: the tests that read some data or config files (card 1626).
    tests may be empty: no test reads those paths (a CI job does)."""
    paths: tuple[str, ...]
    tests: tuple[str, ...] = ()


def worktree_top(repo: Path) -> Path:
    p = subprocess.run(["git", "-C", str(repo), "rev-parse", "--show-toplevel"],
                       capture_output=True)
    if p.returncode != 0:
        raise UsageError(f"not a git repository: {repo}")
    return Path(textio.decode_outside(p.stdout).strip())


def parse(text: str, top: Path | None = None) -> Config:
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        textio.Output.stderr(f'rco: {CONFIG_FILE}: not valid TOML ({type(e).__name__}); settings ignored')
        return Config(top=top)
    backend = doc.get("backend", "sqlite")
    if not isinstance(backend, str) or not backend.strip():
        raise UsageError(f"{CONFIG_FILE}: backend must be a non-empty string")
    store = doc.get("store", {})
    if not isinstance(store, dict):
        raise UsageError(f"{CONFIG_FILE}: [store] must be a table")
    if "path" in store and (not isinstance(store["path"], str) or not store["path"].strip()):
        raise UsageError(f"{CONFIG_FILE}: [store] path must be a non-empty string")
    section = _tests_section(doc)
    sel = doc.get(section, {})
    ignore = sel.get("ignore", []) if isinstance(sel, dict) else None
    if not isinstance(ignore, list) or not all(isinstance(g, str) for g in ignore):
        raise UsageError(f"{CONFIG_FILE}: [{section}] ignore must be a list of globs")
    comps, add = _env_section(sel if isinstance(sel, dict) else {}, section)
    cautious = sel.get("cautious", False) if isinstance(sel, dict) else False
    if not isinstance(cautious, bool):
        raise UsageError(f"{CONFIG_FILE}: [{section}] cautious must be true or false")
    smoke = sel.get("os_smoke", []) if isinstance(sel, dict) else []
    if not isinstance(smoke, list) or not all(isinstance(g, str) for g in smoke):
        raise UsageError(f"{CONFIG_FILE}: [{section}] os_smoke must be a list of globs")
    fps = _fingerprints(sel.get("fingerprint", []) if isinstance(sel, dict) else [], section)
    readers = _readers(sel.get("readers", []) if isinstance(sel, dict) else [], section)
    docs_sec = doc.get("docs", {})
    if not isinstance(docs_sec, dict):
        raise UsageError(f"{CONFIG_FILE}: [docs] must be a table")
    docs_ignore = docs_sec.get("ignore", [])
    if not isinstance(docs_ignore, list) or not all(isinstance(g, str) for g in docs_ignore):
        raise UsageError(f"{CONFIG_FILE}: [docs] ignore must be a list of globs")
    filters_cfg = _filters_section(doc)
    concepts_cfg = _concepts_section(doc, filters_cfg)
    max_tokens = _output_max_tokens(doc)
    return Config(backend.strip(), dict(store), tuple(ignore), top, comps, add, cautious, fps,
                  tuple(docs_ignore), tests_os_smoke=tuple(smoke), tests_readers=readers,
                  filters=filters_cfg, concepts=concepts_cfg, max_tokens=max_tokens)


def _filters_section(doc: dict) -> FilterConfig:
    if "filters" not in doc:
        return FilterConfig()
    preset, threshold, overrides = parse_filter_table(doc["filters"], f"{CONFIG_FILE}: [filters]")
    return merge_filter_configs(FilterConfig(), preset, threshold, overrides)


def _concepts_section(doc: dict, base: FilterConfig) -> FilterConfig:
    if "concepts" not in doc:
        return base
    preset, threshold, overrides = parse_filter_table(doc["concepts"], f"{CONFIG_FILE}: [concepts]")
    return merge_filter_configs(base, preset, threshold, overrides)


def _fingerprints(raw: Any, section: str) -> tuple[Fingerprint, ...]:
    where = f"{CONFIG_FILE}: [[{section}.fingerprint]]"
    if not isinstance(raw, list) or not all(isinstance(t, dict) for t in raw):
        raise UsageError(f"{where} must be an array of tables")
    out = []
    for t in raw:
        vals = {k: t.get(k, []) for k in ("paths", "command", "own", "entry")}
        if not all(isinstance(v, list) and all(isinstance(x, str) and x for x in v) for v in vals.values()):
            raise UsageError(f"{where}: paths, command, own and entry must be lists of strings")
        if not vals["paths"] or not vals["command"]:
            raise UsageError(f"{where}: paths and command are required")
        out.append(Fingerprint(tuple(vals["paths"]), tuple(vals["command"]), tuple(vals["own"]),
                               tuple(vals["entry"])))
    return tuple(out)


def _readers(raw: Any, section: str) -> tuple[Readers, ...]:
    where = f"{CONFIG_FILE}: [[{section}.readers]]"
    if not isinstance(raw, list) or not all(isinstance(t, dict) for t in raw):
        raise UsageError(f"{where} must be an array of tables")
    out = []
    for t in raw:
        vals = {k: t.get(k, []) for k in ("paths", "tests")}
        if not all(isinstance(v, list) and all(isinstance(x, str) and x for x in v) for v in vals.values()):
            raise UsageError(f"{where}: paths and tests must be lists of globs")
        if not vals["paths"]:
            raise UsageError(f"{where}: paths is required")
        out.append(Readers(tuple(vals["paths"]), tuple(vals["tests"])))
    return tuple(out)


def _env_section(sel: dict, section: str) -> tuple[tuple[str, ...] | None, tuple[str, ...]]:
    """[tests.env] components and add, each checked by rco.ci.env.check_component."""
    from rco.ci.env import check_component
    env = sel.get("env", {})
    if not isinstance(env, dict):
        raise UsageError(f"{CONFIG_FILE}: [{section}.env] must be a table")
    out: list[tuple[str, ...] | None] = []
    for key in ("components", "add"):
        val = env.get(key)
        if val is None:
            out.append(None)
            continue
        if not isinstance(val, list) or not all(isinstance(c, str) for c in val):
            raise UsageError(f"{CONFIG_FILE}: [{section}.env] {key} must be a list of strings")
        for c in val:
            why = check_component(c)
            if why:
                raise UsageError(f"{CONFIG_FILE}: [{section}.env] {key}: {c!r}: {why}")
        out.append(tuple(val))
    return out[0], out[1] or ()


def _tests_section(doc: dict) -> str:
    """[tests] (card 1400). The old [affected] still reads, with a warning; both is an error."""
    if "affected" not in doc:
        return "tests"
    if "tests" in doc:
        raise UsageError(f"{CONFIG_FILE}: [affected] and [tests] both set; keep [tests]")
    textio.Output.stderr(f'rco: {CONFIG_FILE}: [affected] is now [tests]; rename the section')
    return "affected"


def load(repo: Path) -> Config:
    top = worktree_top(repo)
    f = top / CONFIG_FILE
    if not f.is_file():
        return Config(top=top)
    try:
        text = textio.decode_outside(textio.read_outside(f))
    except OSError as e:
        raise UsageError(f"{CONFIG_FILE}: unreadable: {e}") from None
    return parse(text, top)


def db_path(cfg: Config) -> Path:
    rel = cfg.store.get("path", DEFAULT_DB)
    p = Path(rel)
    return p if p.is_absolute() else (cfg.top or Path(".")) / p


def open_store(repo: Path, create: bool):
    """The configured Store, or None when create is False and none exists yet.

    create=False is for read-only commands (pack, check): they never create
    a store, so a missing sqlite file gives None.
    """
    cfg = load(repo)
    if cfg.backend == "sqlite":
        from rco.store.sqlite import SqliteStore, ensure_excluded
        db = db_path(cfg)
        if not create:
            return SqliteStore(db) if db.exists() else None
        if "path" not in cfg.store:
            ensure_excluded(repo)  # the default .rco/ never shows up in git status
        db.parent.mkdir(parents=True, exist_ok=True)
        return SqliteStore(db)
    if cfg.backend in NOT_SHIPPED:
        raise UsageError(f"{CONFIG_FILE}: backend {cfg.backend!r} needs {NOT_SHIPPED[cfg.backend]}, "
                         f"which is not shipped yet; use sqlite or an {ENTRY_POINT_GROUP} adapter")
    eps = [ep for ep in metadata.entry_points(group=ENTRY_POINT_GROUP) if ep.name == cfg.backend]
    if not eps:
        raise UsageError(f"{CONFIG_FILE}: no backend {cfg.backend!r} (no {ENTRY_POINT_GROUP} "
                         f"entry point by that name is installed)")
    from rco.store import Store
    store = eps[0].load()(cfg.top, dict(cfg.store))
    if not isinstance(store, Store):
        raise UsageError(f"backend {cfg.backend!r} did not return a Store")
    return store


def _output_max_tokens(doc: dict) -> int | None:
    """[output] max_tokens: a non-negative integer, or absent."""
    if "output" not in doc:
        return None
    sec = doc["output"]
    if not isinstance(sec, dict):
        raise UsageError(f"{CONFIG_FILE}: [output] must be a table")
    if "max_tokens" not in sec:
        return None
    n = sec["max_tokens"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise UsageError(f"{CONFIG_FILE}: [output] max_tokens must be an integer >= 0")
    return n
