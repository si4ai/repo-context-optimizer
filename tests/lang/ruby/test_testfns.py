"""Ruby test functions (rco.lang.ruby.testfns)."""
from rco.lang.engine import scan
from rco.lang.ruby.testfns import TEST_FNS


def _spans(text):
    return [(s.name, s.kind) for s in TEST_FNS.spans(scan(text, "ruby"))]


def test_minitest_defs_and_rspec_examples():
    text = (
        "describe Store do\n"
        "  let(:s) { Store.new }\n"
        "  it \"gets\" do\n    s.get(1)\n  end\n"
        "  it('puts') { s.put(1) }\n"
        "  def helper\n    1\n  end\n"
        "  def test_x\n    helper\n  end\n"
        "  def setup\n  end\n"
        "end\n")
    assert _spans(text) == [("helper", "fn"), ("test_x", "test"), ("setup", "hook"), ("gets", "test"),
                            ("puts", "test")]


def test_rails_test_blocks_and_a_symbol_description():
    text = "class T < ActiveSupport::TestCase\n  test \"does it\" do\n    assert true\n  end\n  it :named do\n  end\nend\n"
    assert _spans(text) == [("does it", "test"), ("named", "test")]


def test_an_example_word_inside_a_string_or_heredoc_is_not_an_example():
    text = "x = <<~EOS\n  it \"nope\" do\n  end\nEOS\n"
    assert _spans(text) == []
