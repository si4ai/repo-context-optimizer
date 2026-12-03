require "minitest/autorun"
require_relative "../lib/fx/tax"

class TaxTest < Minitest::Test
  def test_of
    assert_equal 100, Fx::Tax.of(10)
  end
end
