"""External imports of one Ruby file (rco.lang.ruby.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_ruby_externals_are_the_libraries_no_load_path_of_the_repo_holds():
    files = {"lib/app/util.rb": "module App; end\n",
             "lib/app.rb": ("require 'json'\nrequire 'net/http'\nrequire 'app/util'\nrequire_relative 'app/util'\n"
                            "require 'active_support/core_ext'\n# require 'hidden'\n")}
    assert _ext(files, "lib/app.rb") == ("active_support", "json", "net")
