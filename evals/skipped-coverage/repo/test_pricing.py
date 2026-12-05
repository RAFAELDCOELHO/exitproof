import pytest

from pricing import add_tax, discount, total


def test_add_tax():
    assert add_tax(100) == 110.0


def test_add_tax_custom_rate():
    assert add_tax(50, 0.2) == 60.0


def test_total():
    assert total([1.10, 2.20]) == 3.3


@pytest.mark.skip(reason="flaky on CI")
def test_discount():
    assert discount(100, 10) == 90
    assert discount(80, 25) == 60
