from pkg.report import line


def test_line():
    assert line(10) == "tax=100"
