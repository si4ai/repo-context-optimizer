from pkg.tax import tax


def line(x):
    return f"tax={tax(x)}"
