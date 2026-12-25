from __future__ import annotations

from .vetoes import _rx

DEP_FILES = _rx(
    r"(?:^|/)(?:requirements[^/]*\.(?:txt|in)|constraints[^/]*\.txt|pyproject\.toml|package\.json|Gemfile|"
    r"Cargo\.toml|go\.mod|composer\.json)$")


LOCK_MANIFEST: dict[str, tuple[str, ...]] = {
    "package-lock.json": ("package.json",), "yarn.lock": ("package.json",),
    "pnpm-lock.yaml": ("package.json",), "poetry.lock": ("pyproject.toml",),
    "uv.lock": ("pyproject.toml",), "Pipfile.lock": ("Pipfile",),
    "Cargo.lock": ("Cargo.toml",), "Gemfile.lock": ("Gemfile",),
    "go.sum": ("go.mod",), "composer.lock": ("composer.json",),
}


VENDOR_DIR = _rx(r"(?:^|/)(?:vendor|third_party|third-party|node_modules|extern|external|Pods)/")


POPULAR = frozenset(
    "requests numpy pandas flask django urllib3 setuptools pip wheel boto3 botocore certifi idna "
    "cryptography pyyaml jinja2 click pytest scipy sqlalchemy matplotlib pillow tensorflow torch "
    "colorama cffi pycparser attrs packaging six pytz simplejson aiohttp werkzeug markupsafe "
    "lodash express react axios chalk debug moment commander request async underscore uuid "
    "webpack babel typescript eslint prettier jquery vue angular rimraf mkdirp minimist yargs "
    "dotenv cors mongoose mocha jest semver glob inquirer colors tslib rxjs".split())
