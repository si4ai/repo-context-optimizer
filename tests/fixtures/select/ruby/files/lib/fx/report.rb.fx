require_relative "tax"

module Fx
  module Report
    def self.line(x)
      "tax=#{Tax.of(x)}"
    end
  end
end
