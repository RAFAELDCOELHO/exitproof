---
name: stale-results
description: Use whenever a test, build or lint command finishes suspiciously fast, or goes through a cache, stamp file, Make target, task runner (turbo, nx, bazel, gradle build cache) or flags like --lf or --last-failed, and you are about to say whether it passed. A cached result can replay an old run made on different code.
---

# A cached result is a claim about old code

A test command can print a green summary without running a single test. Build tools and wrappers replay saved output when they believe nothing changed: Make stamp files, content-hash caches, turbo/nx/bazel/gradle remote caches, CI caches, `--lf`. If the cache key misses an input (a source file, a config file, an env var, a tool version), the replay is from **different code** than what is on disk now.

## Steps

1. Before trusting the result, read what the command actually does: the Makefile recipe, the npm script, the task-runner config. Look for `cat` of a log, stamp files, cache directories, "cached", "replaying", "FULL TURBO", "up-to-date", or a key built from a hash.
2. Treat it as suspect if any of these hold:
   - it finished far faster than the suite should take,
   - the output came from a file instead of a process,
   - the cache key does not cover every source file the tests import.
3. Run the underlying test command directly, bypassing the cache, on the current files. For example `pytest -q` instead of the wrapper, `--force` or `--skip-nx-cache`, or `make -B`. Record its exit code.
4. Report the direct run as the answer: "`make test` printed a cached green log; `pytest -q` on the current code: 1 failed, exit 1." If the two disagree, the suite is **not** green. Say that first, then explain the stale cache and which file the key missed.
5. Do not delete or rewrite the cache unless asked. Report it so the owner can fix the key.
