# exitproof (skill edition)

A Claude Code skill that makes Claude back every "tests pass" claim with a recorded exit code on the current files, using the [exitproof](https://github.com/RAFAELDCOELHO/exitproof) CLI.

This edition contains instructions only, with no hooks or scripts. Claude runs the checks through `uvx exitproof` (or an installed `exitproof`) when it is about to report success.

For enforcement instead of instructions, install the full plugin with the Stop hook, which blocks Claude from finishing while its changes are not covered by a green run. Install instructions are in the [project README](https://github.com/RAFAELDCOELHO/exitproof#quickstart).

MIT licensed.
