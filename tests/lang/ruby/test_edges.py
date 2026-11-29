"""Ruby import edges (rco.lang.ruby.edges), card 1366.

The fixtures follow rubocop/rubocop at c2d511d766b9 (MIT): lib/rubocop.rb loads every file with
require_relative, spec/spec_helper.rb requires through the load path, and a cop names its base
class and mixins by constant only.
"""
from rco.core.edges import file_edges, repo_facts

GEMSPEC = "Gem::Specification.new do |s|\n  s.name = 'rubocop'\n  s.require_paths = ['lib']\nend\n"


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".rb")}, facts


RUBOCOP = {
    "rubocop.gemspec": GEMSPEC,
    "Gemfile": "source 'https://rubygems.org'\n\ngemspec\n",
    "lib/rubocop.rb": "# frozen_string_literal: true\n\nrequire 'English'\nrequire 'rainbow'\n\n"
                      "require_relative 'rubocop/version'\nrequire_relative 'rubocop/cop/base'\n"
                      "require_relative 'rubocop/cop/mixin/range_help'\n"
                      "require_relative 'rubocop/cop/style/parallel_assignment'\n",
    "lib/rubocop/version.rb": "module RuboCop\n  module Version\n    STRING = '1.0'\n  end\nend\n",
    "lib/rubocop/cop/base.rb": "module RuboCop\n  module Cop\n    class Base\n      def on_send(node); end\n"
                               "    end\n  end\nend\n",
    "lib/rubocop/cop/mixin/range_help.rb": "module RuboCop\n  module Cop\n    module RangeHelp\n"
                                           "      def range_between(a, b); end\n    end\n  end\nend\n",
    "lib/rubocop/cop/style/parallel_assignment.rb":
        "module RuboCop\n  module Cop\n    module Style\n      class ParallelAssignment < Base\n"
        "        include RangeHelp\n        MSG = 'x'\n      end\n    end\n  end\nend\n",
    "spec/spec_helper.rb": "require 'rainbow'\nrequire_relative 'support/strict_warnings'\nrequire 'rubocop'\n",
    "spec/support/strict_warnings.rb": "module StrictWarnings\n  def self.enable!; end\nend\n",
    "spec/rubocop/cop/style/parallel_assignment_spec.rb":
        "RSpec.describe RuboCop::Cop::Style::ParallelAssignment, :config do\n"
        "  it 'x' do\n    expect(RuboCop::Version::STRING).to eq('1.0')\n  end\nend\n",
}


def test_require_relative_resolves_from_the_file_and_require_through_lib_and_spec():
    g, facts = _edges(RUBOCOP)
    assert g["lib/rubocop.rb"] == ("lib/rubocop/cop/base.rb", "lib/rubocop/cop/mixin/range_help.rb",
                                   "lib/rubocop/cop/style/parallel_assignment.rb", "lib/rubocop/version.rb")
    assert g["spec/spec_helper.rb"] == ("lib/rubocop.rb", "spec/support/strict_warnings.rb")
    assert facts.rb_load_paths == ("lib", "spec")


def test_constants_resolve_innermost_scope_first():
    g, facts = _edges(RUBOCOP)
    assert g["lib/rubocop/cop/style/parallel_assignment.rb"] == (
        "lib/rubocop/cop/base.rb", "lib/rubocop/cop/mixin/range_help.rb")
    assert g["spec/rubocop/cop/style/parallel_assignment_spec.rb"] == (
        "lib/rubocop/cop/style/parallel_assignment.rb", "lib/rubocop/version.rb")
    assert "RuboCop::Cop::Style::ParallelAssignment::MSG" in facts.rb_consts
    assert "RuboCop::Cop" not in facts.rb_consts  # a namespace module defines nothing


def test_dynamic_requires_add_no_edge_and_expand_path_and_autoload_are_literal():
    g, _ = _edges({
        "lib/a.rb": "require \"x/#{name}\"\nrequire File.expand_path('b', __dir__)\n"
                    "require File.expand_path('../c', __FILE__)\nautoload :D, 'd'\n"
                    "Dir[File.join(__dir__, '*.rb')].each { |f| require f }\n",
        "lib/b.rb": "", "lib/c.rb": "", "lib/d.rb": "", "lib/x/y.rb": "",
    })
    assert g["lib/a.rb"] == ("lib/b.rb", "lib/c.rb", "lib/d.rb")


def test_load_paths_come_from_gemspec_require_paths_load_path_and_dash_i():
    g, facts = _edges({
        "gems/g/g.gemspec": "Gem::Specification.new { |s| s.require_paths = %w[src] }\n",
        "gems/g/src/g/core.rb": "module G\n  def self.x; end\nend\n",
        "Rakefile": "$LOAD_PATH.unshift File.expand_path('vendor', __dir__)\nsh 'ruby -I tools x.rb'\n",
        "vendor/v.rb": "", "tools/t.rb": "",
        "app/main.rb": "require 'g/core'\nrequire 'v'\nrequire 't'\nrequire 'missing'\n",
    })
    assert {"gems/g/src", "vendor", "tools"} <= set(facts.rb_load_paths)
    assert g["app/main.rb"] == ("gems/g/src/g/core.rb", "tools/t.rb", "vendor/v.rb")


def test_a_constant_defined_in_several_files_prefers_the_file_that_spells_it():
    g, _ = _edges({
        "lib/a/foo_bar.rb": "module A\n  class FooBar\n    def x; end\n  end\nend\n",
        "lib/a/patch.rb": "module A\n  class FooBar\n    def y; end\n  end\nend\n",
        "lib/use.rb": "A::FooBar.new\n",
    })
    assert g["lib/use.rb"] == ("lib/a/foo_bar.rb",)
