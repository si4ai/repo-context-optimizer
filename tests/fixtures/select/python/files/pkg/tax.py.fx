from pkg.money import cents

RATE = 0.1


def tax(x):
    return cents(x * RATE)
