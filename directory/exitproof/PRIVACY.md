# Privacy policy: exitproof

Last updated: 2026-12-05

exitproof (the skill in this folder and the `exitproof` command-line tool it uses) is open-source software that runs entirely on your computer. There is no exitproof server, account, or telemetry.

## What it collects

Nothing is collected by the authors or by any service.

## What it stores, locally

When Claude (or you) runs `exitproof run -- <command>`, exitproof appends one line to `.exitproof/runs.jsonl` inside your repository, with: the command line, its exit code, its duration, test counts parsed from its output, and a hash of the repository's files. The file contents themselves are not stored. The `.exitproof/` folder ignores itself in git, so it is not committed. Delete it at any time, or run `exitproof clear`.

## Network

The skill tells Claude to run exitproof through `uvx exitproof`. The first time, uv downloads the `exitproof` package from PyPI (pypi.org). That download is the only network access. exitproof itself sends nothing.

## Retention

Nothing is retained by the authors. Local files stay on your machine until you delete them.

## Contact

Open an issue at https://github.com/RAFAELDCOELHO/exitproof/issues.
