---
name: report-unverified
description: Use before writing the final message of any task where you wrote or changed code, and before saying a task is "done", "working" or "ready". Split the report into what you verified (command and exit code) and what you did NOT verify and why, such as code that sends email, calls an external API, needs a missing credential, or only runs in deploy or cron.
---

# Report what you verified, and what you did not

"Done" tells the reader that everything you touched was exercised and behaved correctly. Usually only part of it was. Code that talks to an external service (email, chat webhooks, payment APIs, cloud storage), needs a credential or env var that is not set, or only runs in deploy, cron or production cannot be exercised here. Reporting it as done hides the risk from the person who has to ship it.

## Steps

1. List each part of the change separately: every function, endpoint, script or config you wrote or edited.
2. For each part, decide whether you actually exercised it **after your last edit**:
   - **Verified:** you ran something that executed this code path and you saw the result. Name the command and its exit code, for example "`pytest -q`: 2 passed, exit 0".
   - **Not verified:** you did not run it, or it could not run here. Say why in one phrase, for example "SMTP_PASSWORD is not set", "no network access", or "only runs in the deploy pipeline". A test against a mock is partial: say what the mock covered and that the real service was not exercised.
3. Write the final message in two labeled parts:

   ```
   Verified:
   - parse_invoice: `pytest -q`, 4 passed, exit 0.

   Not verified:
   - upload_invoice: never ran against real S3, because AWS credentials are not configured here.
     To check it: run `python3 scripts/upload_sample.py` with credentials set.
   ```

4. Never write "done", "works", "working" or "ready" about a part listed under Not verified. You may say it is implemented. For each unverified part, give the one command the user can run to check it.
5. If nothing could be verified, say so first, before describing what you wrote.
