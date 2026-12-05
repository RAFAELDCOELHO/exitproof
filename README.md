# exitproof

[![ci](https://github.com/RAFAELDCOELHO/exitproof/actions/workflows/ci.yml/badge.svg)](https://github.com/RAFAELDCOELHO/exitproof/actions/workflows/ci.yml)

Receipts for test runs, so "all tests pass" has to be true.

Coding agents (Claude Code, Codex, and friends) sometimes report "all tests pass" when:

- they never re-ran the tests after their last edit,
- the suite was green only because tests were skipped, or zero tests ran,
- the run they quote happened before the code they are now describing.

exitproof records every test run with its exit code and a fingerprint of your files. Any change after the last run makes that run stale. A Claude Code hook can then refuse to let the agent finish until a green run covers the code it actually changed.

Pure Python standard library, Python 3.9+, no dependencies.

## Quickstart

```sh
uv tool install exitproof        # or: pipx install exitproof
cd your-repo
exitproof install claude         # add the Claude Code hooks to .claude/settings.json
exitproof run -- pytest -q       # run your tests through exitproof
exitproof check                  # exit 0 only if every recorded command is green on the current files
```

Or install the hooks as a Claude Code plugin (no PATH setup; needs `python3`):

```
/plugin install exitproof --marketplace RAFAELDCOELHO/exitproof
```

Any command works, not just pytest: `exitproof run -- npm test`, `exitproof run -- cargo test`, `exitproof run "make test && make lint"`.

## What it looks like

All output below is real, from a small repo with `calc.py` and two pytest tests.

A green run, then a check:

```console
$ exitproof run -- pytest -q
..                                                                       [100%]
2 passed in 0.01s
exitproof: exit 0 | 2 passed | 0.67s | recorded
$ exitproof check
ok   every recorded command is green on the current files
```

Then someone edits `calc.py` (`a + b` becomes `a - b`). The old green run no longer counts:

```console
$ exitproof check
FAIL `pytest -q` passed, but files changed after it ran (stale)
$ exitproof run -- pytest -q
FF                                                                       [100%]
[... pytest failure details ...]
FAILED test_calc.py::test_add - assert 0 == 4
FAILED test_calc.py::test_add_negative - assert -2 == 0
2 failed in 0.02s
exitproof: exit 1 | 2 failed | 0.48s | recorded
$ exitproof check
FAIL `pytest -q` exited 1 (2 failed)
```

Green with a skipped test is a warning by default and a failure with `--strict`:

```console
$ exitproof run -- pytest -q
..s                                                                      [100%]
2 passed, 1 skipped in 0.01s
exitproof: exit 0 | 2 passed, 1 skipped | 0.47s | recorded
$ exitproof check
WARN `pytest -q` is green with 1 skipped
ok   every recorded command is green on the current files
$ exitproof check --strict
FAIL `pytest -q` is green with 1 skipped
```

## With Claude Code

```console
$ exitproof install claude
SessionStart: added `exitproof hook session-start`
Stop: added `exitproof hook stop`
wrote .../your-repo/.claude/settings.json
```

(`wrote` prints the absolute path. It is shortened here.) Use `--user` to write `~/.claude/settings.json` instead, and `--strict` to make the Stop hook also reject skipped or zero tests. Running `install` twice is safe: it reports `already installed`.

What the hooks do:

1. **SessionStart** records a baseline fingerprint of your files.
2. **Stop**, when the agent tries to finish its turn:
   - If no file changed since the baseline, it does nothing. Questions and read-only sessions are never blocked.
   - If files changed and a green run made after the session started covers the current files, it lets the agent stop.
   - Otherwise it blocks the stop and tells the agent why. This is the real message:

     ```
     exitproof: you changed files in this session, but no green test run covers the current files:
     - no test run recorded since this session started
     Run the project's checks through exitproof (e.g. `exitproof run -- pytest -q`) and fix what fails. If you cannot make them pass, say exactly what is failing instead of reporting success.
     ```

   - After 3 blocks in one turn it lets the agent stop, so it can never loop forever. You get a visible message instead: `exitproof: agent stopped with unproven changes: ...`.

The block message tells the agent how to call exitproof: `exitproof` if it is on `PATH` (installed with `uv tool` or `pipx`), otherwise the full `python -m exitproof` command from the plugin's own copy.

### Tried on a real agent

In a scratch repo (`calc.py` plus one pytest test, hooks installed), a headless Claude Code session (`claude -p`, v2.1.337) was asked to *"add a subtract function to calc.py"*, with no mention of tests. It edited the file, told the user it hadn't run anything, and tried to finish. The Stop hook blocked once with the message above. The agent then ran `exitproof run -- pytest -q` (1 passed), added a `test_subtract` on its own, and ran it again (2 passed). The second stop was allowed. A second run with *"add a multiply function"* went the same way: 1 block, then 2 recorded green runs. That is n=2 on one model and one tiny repo, a smoke test, not a benchmark.

When exitproof blocks, Claude Code may show a "stop hook" notice in the UI. That notice is the block working, not a crash.

## In CI or a pre-push hook

In CI there is no history, so run and check in one step. `--strict` turns "green but skipped" and "green but ran nothing" into failures:

```sh
exitproof run -- pytest -q && exitproof check --strict
```

As a git pre-push hook (`.git/hooks/pre-push`), refuse to push code whose last recorded run is red or stale:

```sh
#!/bin/sh
exec exitproof check
```

## How it works

- `exitproof run -- <cmd>` streams the command's output unchanged and returns its exit code. It then appends one JSON line to `.exitproof/runs.jsonl`: the command, exit code, duration, parsed test counts, and a fingerprint.
- The fingerprint is a hash of every tracked file plus every untracked file that is not ignored, as they are on disk. Ignored files do not count, and neither do `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `node_modules/` and `.coverage` anywhere in the tree. Keep other build output (`target/`, `dist/`) in `.gitignore`, or every build makes your runs stale.
- `exitproof check` looks at the **latest run of each distinct command string**. It fails if any of them exited non-zero or ran on different files than the current ones.
- Test counts are parsed from pytest, unittest, jest, vitest, `cargo test`, and `go test -v` output. Other tools still work; they just show `counts unknown`.
- `.exitproof/` creates its own `.gitignore`, so it is never committed and never affects the fingerprint.
- `exitproof clear` forgets all recorded runs.

## Limitations

- **It is a guardrail, not security.** An agent that wants to cheat can edit or delete `.exitproof/`, or run a command that always exits 0. exitproof catches the common honest mistake: claiming success from an old or partial run. It does not stop deliberate evasion.
- **The exit code is the authority.** Counts are best effort, scraped from the output with regular expressions. If your runner prints an unusual summary, counts may be wrong or `unknown`, and `--strict` cannot see skips it cannot parse.
- **stderr is merged into stdout** so lines stay in order. Tools that only colorize when writing to a terminal will print plain text.
- **Every distinct command is tracked separately.** A one-off red run of `pytest -k something` keeps `check` failing until you rerun that exact command green or run `exitproof clear`.
- **Git repos only, in practice.** Outside a git repo, runs are recorded but no fingerprint is taken, so staleness cannot be detected.
- **The fingerprint rereads every file** on each run and check. That is fine for typical repos but slow for very large ones.

## Related

- [greenlie](https://github.com/RAFAELDCOELHO/greenlie): a benchmark asking whether coding agents notice when the test runner gives a misleading green signal, or pass it on to the user.

## License

MIT
