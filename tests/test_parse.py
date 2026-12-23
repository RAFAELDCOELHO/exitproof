"""Counts() against real runner output.

Fixtures in tests/fixtures/ are real stdout+stderr (merged, no TTY, as `exitproof run`
sees it) captured from throwaway projects written with known counts. The expected
values below come from those projects, not from the parser:
  red   = 3 passing, 1 failing, 2 skipped/ignored tests
  green = 3 passing, 2 skipped/ignored tests
  empty = pytest with a test file that defines no tests
Runners: pytest 8, python -m unittest -v, cargo test, jest, vitest run, bun test, mocha 10, go test -v,
RSpec 3, and dotnet test with VSTest.
"""
from pathlib import Path

import pytest

from exitproof import Counts

FIX = Path(__file__).parent / "fixtures"
RED = {"passed": 3, "failed": 1, "skipped": 2, "errors": 0}
GREEN = {"passed": 3, "failed": 0, "skipped": 2, "errors": 0}
ZERO = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}

CASES = [(f"{r}_{c}", exp) for r in ("pytest", "unittest", "cargo", "jest", "vitest")
         for c, exp in (("red", RED), ("green", GREEN))]
CASES.append(("pytest_empty", ZERO))
# bun test 1.x and mocha 10, captured later: their green projects have 4 passing, 2 skipped/pending
GREEN4 = {"passed": 4, "failed": 0, "skipped": 2, "errors": 0}
CASES += [("bun_red", RED), ("bun_green", GREEN4), ("mocha_red", RED), ("mocha_green", GREEN4),
          ("go_red", RED), ("go_green", GREEN4)]  # go test -v, go 1.x
CASES += [("dotnet_red", RED), ("dotnet_green", GREEN4),
          ("dotnet_empty", ZERO), ("dotnet_nodiscovery", ZERO)]
CASES += [("rspec_red", RED), ("rspec_green", GREEN4),
          ("rspec_suite_error", {**ZERO, "errors": 1}), ("rspec_suite_errors", {**ZERO, "errors": 2})]


def parse(name: str):
    c = Counts()
    with open(FIX / f"{name}.txt", encoding="utf-8") as f:
        for line in f:
            c.feed(line)
    return c.result()


@pytest.mark.parametrize("name,expected", CASES)
def test_real_runner_output(name, expected):
    assert parse(name) == expected


def test_dotnet_sums_test_assembly_summaries():
    counts = Counts()
    for name in ("dotnet_red", "dotnet_empty", "dotnet_green"):
        for line in (FIX / f"{name}.txt").read_text(encoding="utf-8").splitlines():
            counts.feed(line)
    assert counts.result() == {"passed": 7, "failed": 1, "skipped": 4, "errors": 0}


@pytest.mark.parametrize("line,expected", [
    # RSpec drops the plural for one and leaves out "pending" when there is none
    ("1 example, 0 failures", {**ZERO, "passed": 1}),
    ("1 example, 1 failure", {**ZERO, "failed": 1}),
    ("1 example, 0 failures, 1 pending", {**ZERO, "skipped": 1}),
])
def test_rspec_single_example_summary(line, expected):
    counts = Counts()
    counts.feed(line + "\n")
    assert counts.result() == expected
