"""Ruby edges from a spelled-out const_get, constantize and safe_constantize (0.3.9 parity batch)."""
from rco.core.edges import file_edges, repo_facts


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".rb")}


LIB = {"lib/app/widget.rb": "module App\n  class Widget\n    def run; end\n  end\n  class Other\n    def go; end\n  end\nend\n",
       "lib/gadget.rb": "class Thing\n  def go; end\nend\n"}


def test_const_get_with_a_literal_path_is_an_edge():
    files = {**LIB, "lib/use.rb": 'Object.const_get("App::Widget")\nconst_get("::Thing")\n'}
    assert _edges(files)["lib/use.rb"] == ("lib/app/widget.rb", "lib/gadget.rb")


def test_const_get_on_a_constant_looks_inside_it():
    files = {**LIB, "lib/use.rb": "App.const_get('Other')\n"}
    assert _edges(files)["lib/use.rb"] == ("lib/app/widget.rb",)


def test_a_literal_string_constantize_and_safe_constantize_are_edges():
    files = {**LIB, "lib/use.rb": 'a = "App::Widget".constantize\nb = \'Thing\'.safe_constantize\n'}
    assert _edges(files)["lib/use.rb"] == ("lib/app/widget.rb", "lib/gadget.rb")


def test_only_a_spelled_out_in_repo_name_is_read():
    rb = ('Object.const_get("App::#{n}")\nconst_get(name)\nconst_get(:Thing)\nObject.const_get("App::" + n)\n'
          '"App::Missing".constantize\nname.constantize\n"App::#{n}".constantize\n"Thing" .upcase\n'
          '# "Thing".constantize\nx = "Object.const_get(\\"Thing\\")"\n')
    assert _edges({**LIB, "lib/use.rb": rb})["lib/use.rb"] == ()


def test_the_same_files_give_the_same_edges():
    files = {**LIB, "lib/use.rb": 'Object.const_get("App::Widget")\n'}
    assert _edges(files) == _edges(files)
