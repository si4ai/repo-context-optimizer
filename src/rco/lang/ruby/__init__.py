"""Ruby: extract.py and edges.py (card 1366). The LANGUAGE spec is in rco.registry (see rco.lang).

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
