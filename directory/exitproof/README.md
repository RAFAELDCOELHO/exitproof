# exitproof (skill edition)

A Claude Code skill that makes Claude back every "tests pass" claim with a recorded exit code on the current files, using the [exitproof](https://github.com/RAFAELDCOELHO/exitproof) CLI.

This edition contains instructions only, with no hooks or scripts. Claude runs the checks through `uvx exitproof` (or an installed `exitproof`) when it is about to report success.

For enforcement instead of instructions, install the full plugin with the Stop hook, which blocks Claude from finishing while its changes are not covered by a green run. Install instructions are in the [project README](https://github.com/RAFAELDCOELHO/exitproof#quickstart).

## Data and network

- exitproof sends no data anywhere: no telemetry, no account, no server.
- The only network access is the package download: the first `uvx exitproof` fetches the `exitproof` package from PyPI (pypi.org). After that it runs from uv's local cache.
- It reads the repository's files only to compute a hash, and writes a local log to `.exitproof/runs.jsonl` (the command, exit code, duration, test counts and the hash). That folder ignores itself in git.

MIT licensed.
