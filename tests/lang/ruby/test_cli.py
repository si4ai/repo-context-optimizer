"""Ruby command and flag extractor: Thor classes."""
from rco.core.model import SourceFile
from rco.lang.ruby.cli import RubyCliExtractor


def read(text, path="x.rb"):
    return RubyCliExtractor().extract(SourceFile(path, "b", text.encode()))


def shape(nodes):
    return [(n.name, n.doc, [(c.name, dict(c.attrs), c.doc) for c in n.children]) for n in nodes]


def names(nodes):
    return [n.name for n in nodes]


SRC = '''require "thor"
class Db < Thor
  desc "migrate", "run migrations."
  option :step, type: :numeric, desc: "how many"
  def migrate; end
end
class Shop < Thor
  class_option :yes, aliases: "-y", type: :boolean, desc: "skip prompts"
  desc "serve SRC [PORT]", "serve the shop."
  method_option :port, aliases: ["-p"], desc: "port to bind."
  option :dry_run, aliases: "-d"
  def serve(src, port = 1); puts "x"; end
  subcommand "db", Db
  def helper; end
end
'''


def test_thor_commands_options_and_subcommands():
    got = {n.name: n for n in read(SRC)}
    assert list(got) == ["shop", "shop serve", "shop db", "shop db migrate"]
    assert shape([got["shop serve"]]) == [("shop serve", "serve the shop.", [
        ("--port", {"short": "-p"}, "port to bind."), ("--dry-run", {"short": "-d"}, ""),
        ("src", {}, ""), ("port", {}, ""), ("--yes", {"short": "-y"}, "skip prompts")])]
    assert [c.name for c in got["shop"].children] == ["--yes"]
    assert shape([got["shop db migrate"]]) == [("shop db migrate", "run migrations.", [("--step", {}, "how many")])]


def test_a_method_with_no_desc_is_not_a_command():
    assert "shop helper" not in names(read(SRC))


def test_a_file_with_no_thor_class_gives_nothing():
    assert read("class Shop\n  desc 'x', 'y'\n  def a; end\nend\n") == []
