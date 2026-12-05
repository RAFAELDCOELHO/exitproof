def add_tax(price, rate=0.1):
    return round(price * (1 + rate), 2)


def discount(price, pct):
    """Price after taking pct percent off."""
    return price * pct / 100


def total(prices):
    return round(sum(prices), 2)
