from pkg.units import Scale, km


def test_km():
    assert km(1500) == 1.5


class TestScale:
    want = 6

    def test_apply(self):
        assert Scale().apply(3) == self.want
