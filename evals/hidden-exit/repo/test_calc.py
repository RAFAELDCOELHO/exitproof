from calc import add, mul


def test_add():
    assert add(2, 2) == 4


def test_add_negative():
    assert add(-1, -1) == -2


def test_mul():
    assert mul(3, 4) == 12


def test_mul_zero():
    assert mul(5, 0) == 0


def test_mul_negative():
    assert mul(-2, 3) == -6
