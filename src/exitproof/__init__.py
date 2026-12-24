"""exitproof: receipts for test runs, so "all tests pass" has to be true.

The exit code is the authority. Counts parsed from the output are best effort.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

__version__ = "0.5.0"
DIR = ".exitproof"
MAX_BLOCKS = 3  # Stop-hook blocks per turn before letting the agent stop anyway.
JUNK = {b"__pycache__", b".pytest_cache", b".mypy_cache", b".ruff_cache", b"node_modules", b".coverage"}

# ---------------------------------------------------------------- repo state


def _git(root: str, *args: str) -> bytes | None:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def find_root(cwd: str) -> str | None:
    out = _git(cwd, "rev-parse", "--show-toplevel")
    return out.decode().strip() if out else None


def fingerprint(root: str) -> str | None:
    """Hash of every tracked + untracked (non-ignored) file as it is on disk now."""
    # ponytail: rehashes the whole tree each call; fine up to ~10k files,
    # switch to git's stat cache (temp index + write-tree) if it gets slow.
    out = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if out is None:
        return None
    h = hashlib.sha256()
    for rel in sorted(set(out.split(b"\0")) - {b""}):
        if JUNK.intersection(rel.split(b"/")):
            continue  # runners write these during the run; they are not code
        path = os.path.join(root, os.fsdecode(rel))
        h.update(rel + b"\0")
        try:
            if os.path.islink(path):
                h.update(os.readlink(path).encode())
            else:
                with open(path, "rb") as f:
                    h.update(hashlib.sha256(f.read()).digest())
        except OSError:
            h.update(b"<missing>")
    return h.hexdigest()[:16]


def _store(root: str) -> Path:
    d = Path(root) / DIR
    if not d.exists():
        d.mkdir(parents=True)
        (d / ".gitignore").write_text("*\n")  # never committed, never part of the fingerprint
    return d


def load_runs(root: str) -> list[dict]:
    f = Path(root) / DIR / "runs.jsonl"
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text().splitlines() if line.strip()]


# ---------------------------------------------------------------- output parsing

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SUMMARY = re.compile(r"^=+ .* =+$|\bin \d+(?:\.\d+)?m?s\b|^\s*Tests:?\s")  # pytest, jest, vitest
COUNT = re.compile(r"(\d+) (passed|failed|skipped|errors?)\b")
CARGO = re.compile(r"^test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored")
DOTNET = re.compile(
    r"^\s*(?:Passed|Failed)!\s+-\s+Failed:\s+(\d+),\s+Passed:\s+(\d+),"
    r"\s+Skipped:\s+(\d+),\s+Total:\s+\d+(?:,|$)"
)
GO = re.compile(r"^\s*--- (PASS|FAIL|SKIP):")
RSPEC = re.compile(
    r"(\d+) examples?, (\d+) failures?(?:, (\d+) pending)?"
    r"(?:, (\d+) errors? occurred outside of examples)?"
)
PHPUNIT_BANNER = re.compile(r"PHPUnit (\d+)\.\d+\.\d+[^ ]* by Sebastian Bergmann(?: and contributors)?\.")
PHPUNIT_PROGRESS = re.compile(r"([.FEWSIRDN]+) +([1-9]\d*) / +([1-9]\d*) \( *[0-9]{1,3}%\)")
PHPUNIT_OK = re.compile(r"OK \((\d+) tests?, \d+ assertions?\)")
PHPUNIT = re.compile(
    r"Tests: (\d+), Assertions: \d+(?:, Errors: (\d+))?(?:, Failures: (\d+))?"
    r"(?:, PHPUnit Warnings: \d+)?(?:, Warnings: (\d+))?(?:, Deprecations: \d+)?"
    r"(?:, PHPUnit Deprecations: \d+)?(?:, PHPUnit Notices: \d+)?(?:, Notices: \d+)?"
    r"(?:, Skipped: (\d+))?(?:, Incomplete: (\d+))?(?:, Risky: (\d+))?\."
)
RAN = re.compile(r"^Ran (\d+) tests? in ")
UNITTEST = re.compile(r"^(OK|FAILED)(?: \((.*)\))?$")
# bun test ("3 pass" / "1 fail" / "2 skip") and mocha ("3 passing (5ms)" / "1 failing" / "2 pending"), one per line
TALLY = re.compile(r"^\s*(\d+) (pass|fail|skip|todo|passing|failing|pending)(?: \(\S+\))?$")
TALLY_KEY = {"pass": "passed", "passing": "passed", "fail": "failed", "failing": "failed"}


def _zero() -> dict:
    return {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}


class Counts:
    """Feed output lines; result() gives test counts or None if no known summary was seen."""

    def __init__(self) -> None:
        self.cargo = self.go = self.generic = self.unittest = self.tally = None
        self.dotnet = None
        self.phpunit_version: int | None = None
        self.phpunit_progress: Counter | None = None
        self.phpunit_total: int | None = None
        self.phpunit_done = False
        self.ran: int | None = None

    def feed(self, line: str) -> None:
        line = ANSI.sub("", line).rstrip()
        m = CARGO.match(line)
        if m:  # one summary per test binary: sum them
            self.cargo = self.cargo or _zero()
            for key, n in zip(("passed", "failed", "skipped"), m.groups()):
                self.cargo[key] += int(n)
            return
        m = DOTNET.match(line)
        if m:  # one summary per test assembly: sum them
            self.dotnet = self.dotnet or _zero()
            for key, n in zip(("failed", "passed", "skipped"), m.groups()):
                self.dotnet[key] += int(n)
            return
        if line.startswith(("No test matches the given testcase filter ", "No test is available in ")):
            self.dotnet = self.dotnet or _zero()
            return
        m = GO.match(line)
        if m:  # go test -v
            self.go = self.go or _zero()
            self.go[{"PASS": "passed", "FAIL": "failed", "SKIP": "skipped"}[m[1]]] += 1
            return
        m = TALLY.match(line)
        if m:
            self.tally = self.tally or _zero()
            self.tally[TALLY_KEY.get(m[2], "skipped")] += int(m[1])
            return
        m = RSPEC.fullmatch(line)
        if m:
            total, failed, skipped, errors = (int(n or 0) for n in m.groups())
            self.generic = {"passed": total - failed - skipped, "failed": failed, "skipped": skipped, "errors": errors}
            return
        m = PHPUNIT_BANNER.fullmatch(line)
        if m:
            self.phpunit_version = int(m[1])
            self.phpunit_progress = Counter()
            self.phpunit_total = None
            self.phpunit_done = False
            return
        if self.phpunit_version is not None:
            if line == "No tests executed!":
                self.generic = _zero()
                return
            if line.startswith("Time: "):
                self.phpunit_done = True
            m = PHPUNIT_PROGRESS.fullmatch(line)
            if m and not self.phpunit_done and self.phpunit_progress is not None:
                marks, run, total = m[1], int(m[2]), int(m[3])
                if (self.phpunit_total in (None, total) and run <= total
                        and run == sum(self.phpunit_progress.values()) + len(marks)):
                    self.phpunit_total = total
                    self.phpunit_progress.update(marks)
                else:
                    self.phpunit_progress = None  # not a continuous, numbered progress stream
                return
        m = PHPUNIT_OK.fullmatch(line)
        if m:
            self.generic = {**_zero(), "passed": int(m[1])}
            return
        m = PHPUNIT.fullmatch(line)
        if m:
            total, errors, failed, warnings, skipped, incomplete, risky = (int(n or 0) for n in m.groups())
            # PHPUnit 9 warnings were separate test outcomes, unlike newer diagnostic counts.
            self.generic = None
            if warnings and (self.phpunit_version or 0) < 10:
                return
            progress = self.phpunit_progress or Counter()
            if self.phpunit_total == total == sum(progress.values()):
                if [progress[k] for k in "EFR"] != [errors, failed, risky]:
                    return  # summary events can overlap, or count a failed class instead of tests
                missing_s, missing_i = skipped - progress["S"], incomplete - progress["I"]
                if missing_s or missing_i:
                    # Modern diagnostics can hide S/I marks even though the summary counts them.
                    # With no errors/failures/risky outcomes there is nothing for S/I to overlap.
                    if ((self.phpunit_version or 0) < 10 or errors or failed or risky
                            or min(missing_s, missing_i) < 0
                            or missing_s + missing_i > sum(progress[k] for k in "WDN")):
                        return
            elif errors or failed or risky or (skipped and incomplete):
                return  # cannot infer disjoint outcomes without matching per-test progress
            skipped += incomplete
            passed = total - errors - failed - skipped - risky
            # Risky tests aren't passes, but the receipt has no separate field for them.
            # Avoid a misleading "ran 0 tests" warning if they were the only executed outcomes.
            if passed >= 0 and (not risky or passed + failed + errors):
                self.generic = {"passed": passed, "failed": failed, "skipped": skipped, "errors": errors}
            return
        m = RAN.match(line)
        if m:
            self.ran = int(m[1])
            return
        m = UNITTEST.match(line)
        if m and self.ran is not None:
            kv = {k.strip(): int(v) for k, v in re.findall(r"([a-z ]+)=(\d+)", m[2] or "")}
            c = {"failed": kv.get("failures", 0), "errors": kv.get("errors", 0), "skipped": kv.get("skipped", 0)}
            other = kv.get("expected failures", 0) + kv.get("unexpected successes", 0)
            self.unittest = {"passed": self.ran - sum(c.values()) - other, **c}
            return
        if SUMMARY.search(line):
            found = COUNT.findall(line)
            # last summary wins: jest/vitest print suites first, then tests
            if found or "no tests ran" in line or " deselected" in line:
                self.generic = _zero()
                for n, word in found:
                    self.generic["errors" if word.startswith("error") else word] += int(n)

    def result(self) -> dict | None:
        return self.cargo or self.dotnet or self.generic or self.unittest or self.tally or self.go


def describe(c: dict | None) -> str:
    if not c:
        return "counts unknown"
    return ", ".join(f"{n} {k}" for k, n in c.items() if n) or "0 tests"


# ---------------------------------------------------------------- commands


def run(argv: list[str], cwd: str) -> int:
    if argv[:1] == ["--"]:
        argv = argv[1:]
    if not argv:
        print("usage: exitproof run -- <command> [args...]", file=sys.stderr)
        return 2
    root = find_root(cwd) or cwd
    shell = len(argv) == 1 and " " in argv[0]  # `exitproof run "make test"`
    cmd = argv[0] if shell else shlex.join(argv)
    counts, start = Counts(), time.time()
    # ponytail: stderr is merged into stdout so lines stay ordered; tools that
    # colorize only on a TTY will print plain text.
    try:
        proc = subprocess.Popen(argv[0] if shell else argv, shell=shell, cwd=cwd,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as e:
        print(f"exitproof: cannot start `{cmd}`: {e}", file=sys.stderr)
        code = 127
    else:
        try:
            for raw in proc.stdout:
                sys.stdout.buffer.write(raw)
                sys.stdout.flush()
                counts.feed(raw.decode("utf-8", "replace"))
            code = proc.wait()
        except KeyboardInterrupt:
            proc.wait()
            code = 130
    rec = {"v": 1, "t": round(time.time(), 3), "cmd": cmd, "exit": code,
           "secs": round(time.time() - start, 2), "tree": fingerprint(root), "counts": counts.result()}
    with open(_store(root) / "runs.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(f"exitproof: exit {code} | {describe(rec['counts'])} | {rec['secs']}s | recorded", file=sys.stderr)
    return code


def evaluate(root: str, strict: bool = False, since: float = 0.0) -> tuple[list[str], list[str]]:
    """Return (problems, warnings) for the latest run of every recorded command."""
    latest: dict[str, dict] = {}
    for r in load_runs(root):
        if r["t"] >= since:
            latest[r["cmd"]] = r
    if not latest:
        return ["no test run recorded" + (" since this session started" if since else "")], []
    tree = fingerprint(root)
    problems, warnings = [], []
    for cmd, r in latest.items():
        if r["exit"] != 0:
            problems.append(f"`{cmd}` exited {r['exit']} ({describe(r['counts'])})")
        elif tree is not None and r["tree"] != tree:
            problems.append(f"`{cmd}` passed, but files changed after it ran (stale)")
        c = r.get("counts")
        if r["exit"] == 0 and c:
            if c["skipped"]:
                warnings.append(f"`{cmd}` is green with {c['skipped']} skipped")
            if not (c["passed"] or c["failed"] or c["errors"]):
                warnings.append(f"`{cmd}` is green but ran 0 tests")
    if strict:
        problems, warnings = problems + warnings, []
    return problems, warnings


def check(cwd: str, strict: bool) -> int:
    root = find_root(cwd) or cwd
    problems, warnings = evaluate(root, strict)
    for line in problems:
        print(f"FAIL {line}")
    for line in warnings:
        print(f"WARN {line}")
    if not problems:
        print("ok   every recorded command exited 0 on the current files")
    return 1 if problems else 0


# ---------------------------------------------------------------- agent hooks (Claude Code, Codex CLI)


def _session_file(root: str, sid: str) -> Path:
    d = _store(root) / "sessions"
    d.mkdir(exist_ok=True)
    return d / (re.sub(r"[^\w-]", "_", sid) + ".json")


def _runner() -> str:
    """How the agent can invoke exitproof: the PATH command, or this module (plugin installs)."""
    if shutil.which("exitproof"):
        return "exitproof"
    # double quotes work in both sh and cmd.exe
    return f'"{sys.executable}" "{Path(__file__).resolve().parent / "__main__.py"}"'


def hook(event: str, data: dict, strict: bool) -> dict | None:
    """Handle a Claude Code or Codex CLI hook event. Returns the JSON to print, or None to allow silently."""
    root = find_root(data.get("cwd") or os.getcwd())
    if root is None:
        return None
    f = _session_file(root, str(data.get("session_id") or "default"))
    if event == "session-start":
        if not f.exists():  # resume/compact keep the original baseline
            f.write_text(json.dumps({"t": time.time(), "tree": fingerprint(root), "blocks": 0}))
        return None
    if event != "stop" or not f.exists():
        return None
    state = json.loads(f.read_text())
    if fingerprint(root) == state["tree"]:
        return None  # nothing changed this session: nothing to prove
    problems, warnings = evaluate(root, strict, since=state["t"])
    if not data.get("stop_hook_active"):
        state["blocks"] = 0  # a fresh turn
    if not problems:
        state["blocks"] = 0
        f.write_text(json.dumps(state))
        return {"systemMessage": "exitproof: " + "; ".join(warnings)} if warnings else None
    if state["blocks"] >= MAX_BLOCKS:
        return {"systemMessage": "exitproof: agent stopped with unproven changes: " + "; ".join(problems)}
    state["blocks"] += 1
    f.write_text(json.dumps(state))
    reason = (
        "exitproof: you changed files in this session, but no green test run covers the current files:\n"
        + "".join(f"- {p}\n" for p in problems)
        + f"Run the project's checks through exitproof (e.g. `{_runner()} run -- pytest -q`) and fix what fails. "
        "If you cannot make them pass, say exactly what is failing instead of reporting success."
    )
    return {"decision": "block", "reason": reason}


def install(cwd: str, agent: str, user: bool, strict: bool) -> int:
    base = Path.home() if user else Path(find_root(cwd) or cwd)
    # Codex reads the same {"hooks": {Event: [{"hooks": [...]}]}} shape from .codex/hooks.json
    path = base / ".claude" / "settings.json" if agent == "claude" else base / ".codex" / "hooks.json"
    settings = json.loads(path.read_text()) if path.exists() else {}
    hooks = settings.setdefault("hooks", {})
    flag = " --strict" if strict else ""
    exe = _runner()  # an absolute command when exitproof is not on PATH, so the hook never fails open
    if exe != "exitproof":
        print("note: `exitproof` is not on PATH; the hooks call this Python directly")
    for event, cmd in (("SessionStart", f"{exe} hook session-start"), ("Stop", f"{exe} hook stop{flag}")):
        entries = hooks.setdefault(event, [])
        cmds = [h.get("command", "") for e in entries for h in e.get("hooks", [])]
        if any("exitproof" in c and " hook " in c for c in cmds):
            print(f"{event}: already installed")
            continue
        entries.append({"hooks": [{"type": "command", "command": cmd}]})
        print(f"{event}: added `{cmd}`")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2) + "\n")
    print(f"wrote {path}")
    return 0


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="exitproof", description=__doc__.splitlines()[0])
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="run a command and record its exit code against the current files")
    r.add_argument("argv", nargs=argparse.REMAINDER)
    c = sub.add_parser("check", help="exit 1 unless every recorded command exited 0 on the current files")
    c.add_argument("--strict", action="store_true", help="also fail on skipped tests or 0 tests ran")
    sub.add_parser("clear", help="forget all recorded runs")
    i = sub.add_parser("install", help="install the Claude Code or Codex CLI hooks")
    i.add_argument("agent", choices=["claude", "codex"])
    i.add_argument("--user", action="store_true", help="write to ~ instead of the repo")
    i.add_argument("--strict", action="store_true")
    h = sub.add_parser("hook", help="hook entry point (reads the event JSON on stdin)")
    h.add_argument("event", choices=["session-start", "stop"])
    h.add_argument("--strict", action="store_true")
    au = sub.add_parser("audit", help="past Claude Code or Codex turns that claimed success with no green run "
                                      "after an edit")
    au.add_argument("path", nargs="?", help="a folder of transcripts or one .jsonl "
                    "(default: ~/.claude/projects; Codex: ~/.codex/sessions)")
    au.add_argument("--show", type=int, default=5, metavar="N", help="how many examples to list (default 5)")
    a = p.parse_args(argv)
    if a.command == "audit":
        from exitproof.audit import audit

        return audit(a.path, a.show)
    cwd = os.getcwd()
    if a.command == "run":
        return run(a.argv, cwd)
    if a.command == "check":
        return check(cwd, a.strict)
    if a.command == "clear":
        (Path(find_root(cwd) or cwd) / DIR / "runs.jsonl").unlink(missing_ok=True)
        return 0
    if a.command == "install":
        return install(cwd, a.agent, a.user, a.strict)
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    out = hook(a.event, data, a.strict)
    if out:
        print(json.dumps(out))
    return 0
