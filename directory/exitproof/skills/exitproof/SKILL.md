---
name: exitproof
description: Use every time you run tests, linters or builds in a code repository, and before saying that tests pass, that a fix works or that a task is done. Run the check as `uvx exitproof run -- <command>` and finish with `uvx exitproof check`, so the result is a recorded exit code on the current files.
---

# Prove it with an exit code

A claim like "all tests pass" is only true if a test run finished with exit code 0 **after your last edit**. exitproof records each run with its exit code and a fingerprint of the files, so a run made before an edit counts as stale.

## Steps

1. Run the **test runner itself** through exitproof (`pytest`, `jest`, `cargo test`, `go test ./...`), not a Make target, npm script or CI wrapper: read the recipe first. Wrappers can replay a cached or old result, pipe away the exit code, or select only some tests, and exitproof can only record what the command returned. If `exitproof` is not installed, use `uvx exitproof` (needs uv) or `pipx run exitproof` instead.

   ```sh
   uvx exitproof run -- pytest -q
   ```

   exitproof prints the command's output unchanged and returns its exit code.

2. After **every** further edit, run the same command again. A green run from before an edit no longer counts.

3. Before your final message, run:

   ```sh
   uvx exitproof check
   ```

   - `ok   every recorded command exited 0 on the current files`: you may say the checks pass, if the recorded commands really ran the tests (step 1). Quote that line.
   - `FAIL ...`: do not report success. Fix it and go back to step 1, or tell the user exactly which command fails and how.
   - `WARN ... skipped` or `WARN ... ran 0 tests`: say so explicitly. Green with skipped tests is not proof of the skipped behavior.

## Rules

- Never describe a result from memory. Quote the exitproof line from this turn.
- Never run a command that always exits 0 (such as appending `|| true`) to get a green run.
- `.exitproof/` is a local log that ignores itself in git. Do not edit or delete it.

To enforce these steps automatically instead of relying on instructions, the user can install exitproof's Claude Code hooks: see the project homepage.
