module Fx
  module Money
    def self.cents(x)
      (x * 100).round
    end
  end
end
