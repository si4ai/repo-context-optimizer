def km(m):
    return m / 1000


class Scale:
    factor = 2

    def apply(self, x):
        return x * self.factor
