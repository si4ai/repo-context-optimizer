require "minitest/autorun"
require_relative "../lib/fx/money"

class MoneyTest < Minitest::Test
  def test_cents
    assert_equal 150, Fx::Money.cents(1.5)
  end
end
