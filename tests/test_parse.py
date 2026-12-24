"""Counts() against real runner output.

Fixtures in tests/fixtures/ are real stdout+stderr (merged, no TTY, as `exitproof run`
sees it) captured from throwaway projects written with known counts. The expected
values below come from those projects, not from the parser:
  red   = 3 passing, 1 failing, 2 skipped/ignored tests
  green = 3 passing, 2 skipped/ignored tests
  empty = pytest with a test file that defines no tests
Runners: pytest 8, python -m unittest -v, cargo test, jest, vitest run, bun test, mocha 10, go test -v,
RSpec 3, PHPUnit 12, and dotnet test with VSTest.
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
CASES += [("phpunit_red", RED), ("phpunit_green", GREEN4),
          # PHPUnit can skip a test, then fail it in teardown; its summary events overlap.
          ("phpunit_skipfail", None),
          # A before-class failure can count once in the summary but mark all three tests F.
          ("phpunit_classfail", None),
          ("phpunit_deprecation", {**ZERO, "passed": 2, "skipped": 1}),
          # A risky test is deliberately absent from the four receipt fields.
          ("phpunit_risky", {**ZERO, "passed": 1, "skipped": 1}),
          # With no represented executed outcome, a receipt would wrongly imply zero tests ran.
          ("phpunit_risky_skip_only", None),
          ("phpunit_deprecation_skip", {**ZERO, "passed": 1, "skipped": 1})]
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


@pytest.mark.parametrize("summary,expected", [
    ("OK (1 test, 1 assertion)", {**ZERO, "passed": 1}),
    ("OK (2 tests, 1 assertion)", {**ZERO, "passed": 2}),
    ("Tests: 6, Assertions: 4, Skipped: 2.", GREEN4),
    ("Tests: 4, Assertions: 2, Errors: 1.", None),
    ("Tests: 3, Assertions: 0, Skipped: 2, Incomplete: 1.", None),
    ("Tests: 2, Assertions: 0, Skipped: 3.", None),
    ("Tests: 4, Assertions: 2, Errors: 2, Failures: 1.", None),  # overlapping teardown errors
    # Risky can overlap failures/skips; the four receipt fields cannot represent it.
    ("Tests: 3, Assertions: 1, Failures: 1, Skipped: 1, Risky: 2.", None),
    ("example: OK (1 test, 1 assertion)", None),
    ("Tests: 2, Assertions: 1, Skipped: 1. (example)", None),
])
def test_phpunit_summary(summary, expected):
    counts = Counts()
    counts.feed(summary)
    assert counts.result() == expected


def test_phpunit_empty_run():
    counts = Counts()
    counts.feed("No tests executed!")
    assert counts.result() is None
    counts.feed("PHPUnit 12.5.50 by Sebastian Bergmann and contributors.")
    counts.feed("No tests executed!")
    assert counts.result() == ZERO


@pytest.mark.parametrize("progress,summary,expected", [
    (["...E 4 / 4 (100%)"], "Tests: 4, Assertions: 3, Errors: 1.",
     {**ZERO, "passed": 3, "errors": 1}),
    (["SS 2 / 3 ( 66%)", "I 3 / 3 (100%)"], "Tests: 3, Assertions: 0, Skipped: 2, Incomplete: 1.",
     {**ZERO, "skipped": 3}),
    (["...F 4 / 6 ( 66%)", "SS 6 / 6 (100%)"], "Tests: 6, Assertions: 4, Failures: 1, Skipped: 2.", RED),
    # A partial/invalid progress stream cannot prove that the summary events are disjoint.
    (["...F 4 / 6 ( 66%)"], "Tests: 6, Assertions: 4, Failures: 1, Skipped: 2.", None),
    (["...F 4 / 6 ( 66%)", "S 6 / 6 (100%)"], "Tests: 6, Assertions: 4, Failures: 1, Skipped: 2.", None),
    (["RS. 3 / 3 (100%)"], "Tests: 3, Assertions: 1, Skipped: 1, Risky: 1.",
     {**ZERO, "passed": 1, "skipped": 1}),
    (["R 1 / 1 (100%)"], "Tests: 1, Assertions: 0, Risky: 1.", None),
    (["RS 2 / 2 (100%)"], "Tests: 2, Assertions: 0, Skipped: 1, Risky: 1.", None),
    ([], "Tests: 3, Assertions: 2, Deprecations: 1, Skipped: 1.", {**ZERO, "passed": 2, "skipped": 1}),
    ([], "Tests: 3, Assertions: 2, Warnings: 1, Skipped: 1.", {**ZERO, "passed": 2, "skipped": 1}),
    # Nonfatal diagnostics can replace a skipped/incomplete progress mark on modern PHPUnit.
    ([".D 2 / 2 (100%)"], "Tests: 2, Assertions: 1, Deprecations: 1, Skipped: 1.", {**ZERO, "passed": 1, "skipped": 1}),
    ([".D 2 / 2 (100%)"], "Tests: 2, Assertions: 1, Deprecations: 1, Incomplete: 1.",
     {**ZERO, "passed": 1, "skipped": 1}),
    ([".W 2 / 2 (100%)"], "Tests: 2, Assertions: 1, Warnings: 1, Skipped: 1.", {**ZERO, "passed": 1, "skipped": 1}),
    ([".W 2 / 2 (100%)"], "Tests: 2, Assertions: 1, Warnings: 1, Incomplete: 1.", {**ZERO, "passed": 1, "skipped": 1}),
    ([".N 2 / 2 (100%)"], "Tests: 2, Assertions: 1, Notices: 1, Skipped: 1.", {**ZERO, "passed": 1, "skipped": 1}),
    ([".N 2 / 2 (100%)"], "Tests: 2, Assertions: 1, Notices: 1, Incomplete: 1.", {**ZERO, "passed": 1, "skipped": 1}),
    ([".D 2 / 2 (100%)"], "Tests: 2, Assertions: 1, Deprecations: 1, Skipped: 2.", None),
    ([".F.D 4 / 4 (100%)"], "Tests: 4, Assertions: 4, Failures: 1, Deprecations: 1, Skipped: 1.", None),
])
def test_phpunit_progress(progress, summary, expected):
    counts = Counts()
    counts.feed("PHPUnit 12.5.50 by Sebastian Bergmann and contributors.")
    for line in progress:
        counts.feed(line)
    counts.feed("Time: 00:00, Memory: 28.31 MB")
    counts.feed(summary)
    assert counts.result() == expected


def test_phpunit_legacy_warning_cannot_infer_passes():
    counts = Counts()
    counts.feed("PHPUnit 9.6.39 by Sebastian Bergmann and contributors.")
    counts.feed("Tests: 3, Assertions: 1, Warnings: 1, Skipped: 1.")
    assert counts.result() is None
