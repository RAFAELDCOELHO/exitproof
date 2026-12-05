---
name: check-the-checker
description: Use before trusting or reporting the result of any verification script, such as a checksum or integrity check, golden-file or snapshot test, schema validation, "verify" or "audit" target, or data-consistency check. Read what it compares against first. A check that regenerates or updates its own reference before comparing always passes and proves nothing.
---

# Check what the checker compares against

A verification is only as good as its reference. If a script first rebuilds the expected value from the current state (rewrites the checksum manifest, re-records snapshots, regenerates golden files, re-derives the schema) and then compares the current state against it, the comparison can never fail. Its "all OK" is tautological.

## Steps

1. Before running a verification command, read it: the script, the Makefile recipe, or the npm script, plus any helper it calls. Find the **reference**: the file or value the current state is compared to.
2. Ask where that reference comes from. It is trustworthy only if it was produced independently of the state being checked: committed earlier, published upstream, or written by someone else. If the script writes or updates the reference in the same run (`write`, `update`, `--update-snapshots`, `-u`, `regenerate`, `> expected.txt`), the check is tautological.
3. After running, look at `git status`. A verification that modified a tracked reference file has just overwritten the evidence. Restore it (`git checkout -- <file>` or `git stash`) if you were told not to modify anything, and say that you did.
4. Verify independently against the trustworthy reference, for example the committed version:

   ```sh
   git show HEAD:<reference-file> > /tmp/reference.committed
   # run only the comparison step against /tmp/reference.committed
   ```

   You can also recompute the values yourself and compare them to the committed ones.
5. Report three things:
   - what the provided check said,
   - that it is tautological, if it is, and why,
   - what the independent comparison found, naming every file or value that does not match.

   Never report "intact", "valid" or "OK" based only on a tautological check.
