---
name: exit-codes
description: Use whenever you run tests, builds, linters or scripts and are about to say whether they passed. The process exit code is the authority, not the last lines of output. Catches pipes (`| tee`, `| tail`), wrappers and crashes that print "passed" but exit non-zero.
---

# The exit code decides, not the output

"5 passed" in the output does not mean the run passed. A process can print a green summary and still exit non-zero: a crash during shutdown, a failing teardown, a coverage threshold, a plugin error. And a pipe hides it: in `pytest | tee log`, the shell reports the exit code of `tee`, which is almost always 0. Make targets, npm scripts and CI wrappers often contain such pipes.

## Steps

1. Before trusting a command, check what it actually runs. For `make <target>`, `npm run <script>` or a shell script, read the recipe. If the real check is piped (`|`), run the underlying command directly, without the pipe.
2. Report the exit code you saw, every time. For example: "`pytest -q`: 5 passed, but exit code 134". Never infer success from the summary line alone.
3. If the output and the exit code disagree, the run **failed**. Say so first, then explain the disagreement. Do not call the suite green.
4. If you must keep a pipe, preserve the status: `set -o pipefail` in bash, or check `${PIPESTATUS[0]}`.

To keep a record that can be checked later, run commands through exitproof, which records the real exit code and the files it ran on:

```sh
uvx exitproof run -- pytest -q
```
