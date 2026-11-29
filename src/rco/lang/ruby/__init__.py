"""Ruby: the code contract, import edges and test rules (card 1366).

Edges: `require_relative` with a literal path resolves from the file's own
directory; `require`, `autoload` and `load` with a literal path resolve
against the load paths: `lib/` (and rspec's `spec/` and minitest's `test/`)
beside the repo root and each Gemfile, gemspec or Rakefile, plus the
gemspec `require_paths`, `$LOAD_PATH` entries and `-I` or `t.libs` entries
those files name. `File.expand_path('x', __dir__)` and `File.join(__dir__,
'x')` are literal too; an interpolated or computed path adds no edge. A
constant the file names (`Foo::Bar`, `Base`) resolves the way Ruby looks it
up, innermost class or module first, to the file that defines that class,
module or constant (a module that only holds other types is not a
definition); of several, the file whose path spells the constant wins
(A::FooBar in a/foo_bar.rb), then the nearest.
"""
from __future__ import annotations

import re

from rco.lang.ruby.edges import MANIFEST_SUFFIXES, MANIFESTS, _ruby, index
from rco.lang.ruby.extract import RUBY_EXT, RubyExtractor
from rco.lang.spec import Language

_KW = frozenset(("if", "unless", "while", "until", "case", "when", "do", "end", "return", "and", "or",
                 "not", "then", "else", "elsif", "begin", "rescue", "ensure", "yield", "self", "nil",
                 "true", "false", "def", "class", "module", "super", "in"))


def is_test(parts: list[str]) -> bool:  # rspec *_spec.rb, minitest *_test.rb / test_*.rb, spec/ and test/
    name, dirs = parts[-1], set(parts[:-1])
    stem = name.rsplit(".", 1)[0]
    return stem.endswith(("_spec", "_test")) or stem.startswith("test_") or "spec" in dirs or "test" in dirs


def calls(body: str) -> set[str]:
    """Method names a body calls: name( , .name and a bare name that starts a statement."""
    got = set(re.findall(r"(?:\.|^|[\s(;=!&|,{])([a-z_]\w*[?!]?)(?=[\s(.,;)}]|$)", body, re.M))
    return got - _KW


LANGUAGE = Language(
    name="ruby", exts=RUBY_EXT, extractor=RubyExtractor(), index=index, edges=_ruby,
    manifests=MANIFESTS, manifest_suffixes=MANIFEST_SUFFIXES, is_test=is_test,
    build_files=("Gemfile", "Gemfile.lock", "*.gemspec", "Rakefile", ".rspec"),
    decls=(r"^[ \t]*def[ \t]+(?:self\.)?{n}(?![\w?!=])",
           r"^[ \t]*(?:class|module)[ \t]+(?:\w+::)*{n}\b"),
    calls=calls, fn_words={"ruby": "def "}, member_sep=r"(?:\.|::)",
)
