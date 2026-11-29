"""Ruby spec: registration, test files, build files and the call rule (rco.lang.ruby), card 1366."""
from rco.ci.affected import is_test
from rco.extract import EXTRACTORS
from rco.lang.ruby import LANGUAGE
from rco.lang.ruby.extract import RubyExtractor
from rco.registry import lang_of


def test_ruby_is_registered_and_claims_ruby_files():
    assert "ruby" in [e.name for e in EXTRACTORS]
    assert RubyExtractor().claims("lib/a.rb") and RubyExtractor().claims("tasks/x.rake")
    assert not RubyExtractor().claims("a/b.py")
    assert lang_of("lib/rubocop/cop/base.rb") == "ruby"


def test_spec_and_test_files_are_tests_for_affected():
    for p in ("spec/rubocop/cop/base_spec.rb", "test/models/user_test.rb", "test_helper.rb", "lib/x_spec.rb"):
        assert is_test(p), p
    assert not is_test("lib/rubocop/cop/base.rb")


def test_gem_files_are_build_files():
    from rco.ci.affected import BUILD_FILES, is_infra
    assert "Gemfile.lock" in BUILD_FILES["ruby"]
    for n in ("Gemfile", "Gemfile.lock", "rubocop.gemspec", "Rakefile", ".rspec"):
        assert is_infra(n) and is_infra(f"gems/x/{n}"), n


def test_calls_read_bare_and_dotted_method_names():
    got = LANGUAGE.calls("  add_offense(node) do |c|\n    autocorrect c\n  end\n  x.foo? && bar\n")
    assert {"add_offense", "autocorrect", "foo?", "bar"} <= got and "do" not in got and "end" not in got
