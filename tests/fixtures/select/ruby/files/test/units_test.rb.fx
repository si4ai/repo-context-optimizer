require "minitest/autorun"
require_relative "../lib/fx/units"

class UnitsTest < Minitest::Test
  def test_km
    assert_equal 1.5, Fx::Units.km(1500)
  end
end
