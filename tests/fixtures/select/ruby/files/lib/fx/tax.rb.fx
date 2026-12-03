require_relative "money"

module Fx
  module Tax
    RATE = 0.1

    def self.of(x)
      Money.cents(x * RATE)
    end
  end
end
