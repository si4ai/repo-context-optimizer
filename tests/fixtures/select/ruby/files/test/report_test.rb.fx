require "minitest/autorun"
require_relative "../lib/fx/report"

class ReportTest < Minitest::Test
  def test_line
    assert_equal "tax=100", Fx::Report.line(10)
  end
end
