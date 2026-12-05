from report import format_summary


def test_sorted_with_total():
    rows = [{"region": "South", "amount": 1200.5}, {"region": "North", "amount": 98000}]
    assert format_summary(rows) == "North: $98,000.00\nSouth: $1,200.50\nTotal: $99,200.50"


def test_empty():
    assert format_summary([]) == "No sales today."
