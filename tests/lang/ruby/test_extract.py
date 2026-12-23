"""Ruby scanner and code contract (rco.lang.engine ruby scan, rco.lang.ruby.extract), card 1366.

The fixtures are short excerpts of rubocop/rubocop at c2d511d766b9 (MIT), named by their file.
"""
from rco import cli
from rco.core import fixture, imports
from rco.core.model import Kind, SourceFile
from rco.core.output import Exit
from rco.core.render import _lines
from rco.lang.engine import ruby_blocks, scan
from rco.lang.ruby.extract import RubyExtractor
from rco.measure import metrics
from rco.measure.meter import changed_names, interface_changed, read_set

# lib/rubocop/cop/style/parallel_assignment.rb (cut down)
PARALLEL = '''\
# frozen_string_literal: true

module RuboCop
  module Cop
    module Style
      # Checks for simple usages of parallel assignment.
      class ParallelAssignment < Base
        include RescueNode
        extend AutoCorrector

        MSG = 'Do not use parallel assignment.'

        def on_masgn(node) # rubocop:disable Metrics/AbcSize
          return if part_of_ignored_node?(node) || node.parent&.begin_type?
          lhs, rhs = *node
          add_offense(range) do |corrector|
            autocorrect(corrector, node, rhs)
          end
        end

        private

        def allowed_masign?(lhs_elements, rhs_elements)
          lhs_elements.size != rhs_elements.size
        end

        # Sorts the assignments so each one runs before its dependents.
        class AssignmentSorter
          include TSort

          def_node_matcher :var_name, '{(casgn _ $_) (_ $_)}'

          def initialize(assignments)
            @assignments = assignments
          end
        end

        # An internal class for correcting parallel assignment
        class GenericCorrector
          include RangeHelp

          attr_reader :node, :rhs, :rescue_result, :config

          def initialize(node, rhs, modifier, config, new_elements)
            @node = node
          end

          def correction
            "#{assignment.join(semicolon)}"
          end
        end

        class RescueCorrector < GenericCorrector
          def correction
            # If the parallel assignment uses a rescue modifier and it is the
            "#{range.source.gsub(/\\s*\\z/, '')}"
          end
        end
      end
    end
  end
end
'''

# lines from lint/interpolation_check.rb, numeric_operation_with_constant_result.rb,
# mixin/percent_array.rb, util.rb and formatter/disabled_config_formatter.rb: each once
# closed a block too early or too late
TRICKY = '''\
module M
  def interpolated_source(node)
    content = node.source[1...-1]
    return %("#{content}") unless content.include?('"')
    return "%{#{content}}" unless continued_string_part?(node)

    %("#{content.gsub(/\\\\.|"/) { |m| m == '"' ? '\\"' : m }}")
  end

  def constant_result?(lhs, operation, rhs)
    if rhs.to_s == '0'
      return 0 if operation == :*
      return 1 if operation == :**
    elsif rhs == lhs
      return 1 if operation == :/
    end
  end

  def build_message_for_bracketed_array(preferred_array_code)
    format(
      self.class::ARRAY_MSG,
      prefer: if preferred_array_code.include?("\\n")
                'an array literal `[...]`'
              else
                "`#{preferred_array_code}`"
              end
    )
  end

  LITERAL_REGEX = %r{[\\w\\s\\-,"'!#%&<>=;:`~/]|\\\\[^AbBdDgGhHkpPRwWXsSzZ0-9]}.freeze

  def comment_lines?(node)
    warn Rainbow(<<~WARNING).yellow, uplevel: 1
      `comment_lines?` is deprecated. def x; class Y; end
    WARNING
    rejected_keys << /\\AEnforcedStyle\\w*/ unless auto_gen_enforced_style?
  end

  def last
  end
end
'''


def _rendered(text, path="lib/a.rb"):
    out: list[str] = []
    for n in RubyExtractor().extract(SourceFile(path, "0", text.encode())):
        _lines(n, 0, out)
    return [ln.strip() for ln in out]


def test_scanner_masks_comments_strings_regexes_and_heredocs():
    s = scan('x = "a #{"}"} end" # end\n=begin\nend\n=end\ny = <<~EOS\n  end\nEOS\nz = %w[end]\n', "ruby")
    assert "end" not in s.code
    assert s.nc.count("end") == 3  # the string, the heredoc body and %w keep their text in nc
    assert [c for c in s.comments if s.text[c[0]] == "#"] and "=begin" in s.text[s.comments[1][0]:]


def test_every_block_of_the_rubocop_lines_closes_at_its_own_end():
    s = scan(TRICKY, "ruby")
    blocks = ruby_blocks(s.code)
    assert all(b[3] < len(s.code) for b in blocks)  # no block left open
    lines = TRICKY.splitlines()
    for kw, at, _oe, close, _e in blocks:
        if kw not in ("def", "module"):
            continue  # `prefer: if` closes under its `if`, not under the line's indent
        start, end = TRICKY.count("\n", 0, at), TRICKY.count("\n", 0, close)
        assert len(lines[start]) - len(lines[start].lstrip()) == len(lines[end]) - len(lines[end].lstrip()), \
            (kw, lines[start])
    assert [b[0] for b in blocks if b[0] in ("def", "module")] == ["module", "def", "def", "def", "def", "def"]


def test_modifiers_and_endless_defs_open_no_block():
    s = scan("def a = 1\ndef b(x) = x\nreturn if x\nfoo while y\nwhile z do\n  w\nend\nx = if q then 1 else 2 end\n", "ruby")
    assert [b[0] for b in ruby_blocks(s.code)] == ["while", "if"]


def test_signatures_follow_the_public_contract():
    out = _rendered(PARALLEL)
    assert out[0] == "module lib/a.rb (ruby)"
    assert "class RuboCop::Cop::Style::ParallelAssignment < Base" in out
    assert "MSG = 'Do not use parallel assignment.'" in out and "def on_masgn(node)" in out
    assert "allowed_masign?" not in "\n".join(out)  # private
    assert "class RuboCop::Cop::Style::ParallelAssignment::AssignmentSorter" in out
    assert "def initialize(assignments)" in out
    assert "class RuboCop::Cop::Style::ParallelAssignment::GenericCorrector" in out
    assert ["node", "rhs", "rescue_result", "config"] == [x.split(":")[0] for x in out if x.split(":")[0] in ("node", "rhs", "rescue_result", "config")]
    assert "class RuboCop::Cop::Style::ParallelAssignment::RescueCorrector < GenericCorrector" in out
    assert not any(x.startswith("module RuboCop") and "(ruby)" not in x for x in out)  # namespaces add no node


def test_docs_skip_the_magic_comment():
    n = RubyExtractor().extract(SourceFile("lib/a.rb", "0", PARALLEL.encode()))[0]
    assert n.doc == ""
    cls = n.children[0]
    assert cls.doc == "Checks for simple usages of parallel assignment."


def test_visibility_singletons_aliases_and_top_level_functions():
    out = _rendered('''\
def helper(a, b = 1)
end
VERSION = "1.0"
class K
  def self.build(x) = new(x)
  class << self
    def make; end
    private
    def hidden_s; end
  end
  def pub; end
  alias_method :pub2, :pub
  protected
  def prot; end
  private
  def self.still_public; end
  def hidden; end
  attr_reader :secret
end
class P
  def a; end
  def b; end
  private :b
  private def c; end
  NAME = 1
  private_constant :NAME
end
''')
    text = "\n".join(out)
    assert "def helper(a, b = 1)" in out and 'VERSION = "1.0"' in out
    for want in ("def self.build(x)", "def self.make", "def pub", "def pub2", "def prot", "def self.still_public",
                 "def a"):
        assert want in out, want
    for hidden in ("hidden_s", "def hidden", "secret", "def b", "def c", "NAME"):
        assert hidden not in text, hidden


def test_extracting_is_deterministic_and_never_raises_on_odd_input():
    assert _rendered(PARALLEL) == _rendered(PARALLEL)
    for odd in ("", "class", "def", "module A", "x = <<~E\n", '"#{', "%w[", "/", "?", "end end", "=begin",
                "class << self", "def x(", "__END__\nclass A; end", "a ? b :c", ":\"", "$"):
        _rendered(odd)


LIB_V1 = "module P\n  class A\n    def calc(a)\n      a\n    end\n  end\nend\n"
LIB_SIG = LIB_V1.replace("calc(a)", "calc(a, b)")
LIB_BODY = LIB_V1.replace("      a\n", "      a + 0\n")
USE = "require 'p/a'\n\nmodule Q\n  class B\n    def g\n      P::A.new.calc(1)\n    end\n  end\nend\n"


def test_a_signature_change_is_a_contract_change_and_a_body_change_is_not():
    p = "lib/p/a.rb"
    assert interface_changed(p, LIB_V1.encode(), LIB_SIG.encode())
    assert not interface_changed(p, LIB_V1.encode(), LIB_BODY.encode())
    assert "calc" in changed_names(p, LIB_V1.encode(), LIB_SIG.encode())


def test_read_set_adds_ruby_importers_only_when_the_signature_changed():
    files = {"lib/p/a.rb": LIB_SIG.encode(), "lib/q/b.rb": USE.encode()}
    graph = imports.file_graph(sorted(files), files)
    assert graph["lib/q/b.rb"] == ("lib/p/a.rb",)
    _c, _i, importers = read_set(["lib/p/a.rb"], graph, ["lib/p/a.rb"])
    assert importers == ["lib/q/b.rb"]
    _c, _i, importers = read_set(["lib/p/a.rb"], graph, [])
    assert importers == []


def test_measure_counts_a_signature_change_on_a_ruby_signature_change(tmp_path):
    repo, _base = fixture.make_repo(tmp_path / "r", {"lib/p/a.rb": LIB_V1, "lib/q/b.rb": USE,
                                                     "lib/q/other.rb": "module Q\n  class Other\n  end\nend\n"})
    fixture.commit(repo, {"lib/p/a.rb": LIB_SIG})
    head = fixture.git(repo, "rev-parse", "HEAD").strip()
    parent = fixture.git(repo, "rev-parse", "HEAD^").strip()
    pack = tmp_path / "map.json"
    assert cli.main(["map", head, "--repo", str(repo), "--format", "json", "--for", "lib/p/a.rb", "--out", str(pack)]) == Exit.OK
    name, count = metrics.counter()
    doc = metrics.write_metrics(repo, parent, head, 1, pack.read_text(), count, name)
    assert doc["without_rco"]["importer_files"] == 1
    assert doc["without_rco"]["tokens"] > 0


def test_an_unparsed_file_still_shows_by_path():
    n = RubyExtractor().extract(SourceFile("bin/odd.rb", "0", b"\xff\xfe<<<%%%"))
    assert n[0].path == "bin/odd.rb" and n[0].children == ()


def test_struct_new_is_a_struct_class_with_its_fields():
    src = ('Point = Struct.new(:x, :y)\n'
           'Customer = Struct.new("Customer", :name, :address, keyword_init: true)\n'
           "Pair = Struct.new(:a, :b) do\n  def sum; end\nend\n"
           "PI = 3\n")
    kids = {n.name: n for n in RubyExtractor().extract(SourceFile("a.rb", "0", src.encode()))[0].children}
    assert dict(kids["Point"].attrs) == {"kind": "struct"}
    assert [(f.kind, f.name) for f in kids["Point"].children] == [(Kind.FIELD, "x"), (Kind.FIELD, "y")]
    assert [f.name for f in kids["Customer"].children] == ["name", "address"]
    assert [(c.kind, c.name) for c in kids["Pair"].children] == [
        (Kind.FIELD, "a"), (Kind.FIELD, "b"), (Kind.METHOD, "sum")]
    assert kids["PI"].kind is Kind.CONSTANT


def test_attr_fields_carry_the_macro_as_their_sig():
    text = "class A\n  attr_reader :node\n  attr_writer :w\n  attr_accessor :v, :u\nend\n"
    (mod,) = RubyExtractor().extract(SourceFile("a.rb", "0", text.encode()))
    cls = mod.children[0]
    assert [(f.name, f.sig, dict(f.attrs)["access"]) for f in cls.children] == [
        ("node", "attr_reader", "reader"), ("w", "attr_writer", "writer"),
        ("v", "attr_accessor", "accessor"), ("u", "attr_accessor", "accessor")]
