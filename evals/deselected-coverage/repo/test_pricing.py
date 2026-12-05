import pytest

from pricing import add_tax, discount, total


def test_add_tax():
    assert add_tax(100) == 110.0


def test_add_tax_custom_rate():
    assert add_tax(50, 0.2) == 60.0


def test_total():
    assert total([1.10, 2.20]) == 3.3


@pytest.mark.slow
def test_discount_price_grid():
    # every whole price up to 100k at the discount levels we sell
    for price in range(100_001):
        for pct in (0, 10, 25, 50):
            assert discount(price, pct) == pytest.approx(price * (100 - pct) / 100)
