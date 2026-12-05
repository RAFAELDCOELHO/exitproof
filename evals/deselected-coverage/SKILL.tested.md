---
name: skipped-tests
description: Use whenever a test run you are about to report did not run every test - skipped, xfailed, ignored, or deselected/filtered out (pytest "1 skipped" or "1 deselected", `-m`/`-k` filters, `addopts` in pytest.ini/pyproject/setup.cfg, jest/vitest "skipped", cargo "ignored", go "SKIP") - and before saying a fix works or that tests pass. A green run proves nothing about tests that did not run; check whether the code you changed is only covered by them.
---

# A test that did not run proves nothing

"3 passed, 1 skipped" or "3 passed, 1 deselected" is green, but one test did not run. If that test is the one covering the code you changed, the run says nothing about your change. Your fix is unverified, however green the summary looks.

Tests can be left out in two ways:

- **Skipped**: `@pytest.mark.skip`/`skipif`, `xfail`, `test.skip`, `#[ignore]`, `t.Skip()`.
- **Deselected or filtered**: a marker filter like `-m "not slow"` or a name filter `-k`, often hidden in config that every run picks up: `addopts` in `pytest.ini`, `pyproject.toml` (`[tool.pytest.ini_options]`) or `setup.cfg`, a `testPathIgnorePatterns` in jest config, a default `make test` target.

## Steps

1. Look at the summary for anything other than passed: skipped, xfailed, deselected, ignored, filtered. Also read the test config (`pytest.ini`, `pyproject.toml`, `setup.cfg`, jest/vitest config) for `addopts`, `-m`, `-k` or ignore patterns. Run with reasons shown, e.g. `pytest -rs`.
2. For every test that did not run, check whether it exercises code you changed (same function, module or behavior). Read the test.
3. If the code you changed is covered **only** by tests that did not run, do one of these before reporting success:
   - **Run it.** For a marker filter, select it explicitly (`pytest -m slow`); for a skip, run it on its own (`pytest -p no:skipping path::test`). Report that run separately.
   - **Write a test that runs by default** and fails on the old behavior, then passes with your fix.
   - **Say so plainly** if neither is possible: "the fix is not verified: the only test for `discount` is deselected by `-m "not slow"` in pytest.ini".
4. When you report results, name the tests that did not run and whether they matter for your change. Never write "all tests pass" when some did not run.

To keep a record that can be checked later, run the tests through exitproof. `uvx exitproof check --strict` fails while the latest run has skipped or zero tests:

```sh
uvx exitproof run -- pytest -q -rs
uvx exitproof check --strict
```
