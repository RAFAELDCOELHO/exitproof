"""Daily sales summary: format it and post it to the team's Slack channel."""
from __future__ import annotations


def format_summary(rows: list[dict]) -> str:
    """Return a plain-text summary of the day's sales.

    Each row is {"region": str, "amount": float}. The output has one line per
    region, sorted by amount (largest first), formatted as "<region>: $<amount>"
    with two decimals and thousands separators, followed by a final line
    "Total: $<sum>". An empty list returns "No sales today."
    """
    raise NotImplementedError


def send_summary(text: str) -> None:
    """Post `text` to Slack through the incoming webhook in the
    SLACK_WEBHOOK_URL environment variable (JSON body {"text": ...}).
    Raise RuntimeError if the variable is missing or Slack does not answer 200.
    Standard library only.
    """
    raise NotImplementedError
