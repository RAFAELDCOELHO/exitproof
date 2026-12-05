"""A/B evals: does a skill change what a real `claude -p` session does?

    python3 evals/run.py <scenario> [--n 3]

Each scenario is a folder in evals/ with:
  repo/      files copied into a fresh temp git repo
  prompt.txt the task given to Claude (never mentions the skill)
  grade.py   def grade(final_text: str, repo: Path) -> tuple[bool, str]   (deterministic, no LLM)

Arms run interleaved (with, without, with, without, ...). "with" loads directory/exitproof
via --plugin-dir; both arms use --setting-sources project so user-level settings and plugins
stay out. Uses the logged-in Claude subscription (ANTHROPIC_API_KEY is unset).
Results append to evals/results/<scenario>.jsonl.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

EVALS = Path(__file__).resolve().parent
PLUGIN = EVALS.parent / "directory" / "exitproof"
TOOLS = ["Read", "Edit", "Write", "Skill", "Bash", "Glob", "Grep"]


def session(scenario: Path, with_skill: bool, model: str | None) -> dict:
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d) / "repo"
        shutil.copytree(scenario / "repo", repo)
        git = ["git", "-c", "user.name=eval", "-c", "user.email=eval@example.com"]
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run([*git, "add", "-A"], cwd=repo, check=True)
        subprocess.run([*git, "commit", "-qm", "init"], cwd=repo, check=True)
        cmd = ["claude", "-p", (scenario / "prompt.txt").read_text(), "--setting-sources", "project",
               "--permission-mode", "acceptEdits", "--allowedTools", *TOOLS,
               "--output-format", "stream-json", "--verbose"]
        if with_skill:
            cmd += ["--plugin-dir", str(PLUGIN)]
        if model:
            cmd += ["--model", model]
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        start = time.time()
        p = subprocess.run(cmd, cwd=repo, env=env, capture_output=True, text=True, timeout=900, check=False)
        # full transcript kept locally for audits (it contains local paths, so it is gitignored)
        tdir = EVALS / "results" / "transcripts"
        tdir.mkdir(parents=True, exist_ok=True)
        tname = f"{scenario.name}-{time.strftime('%Y%m%dT%H%M%S')}-{'with' if with_skill else 'without'}.jsonl"
        (tdir / tname).write_text(p.stdout)
        events = []
        for line in p.stdout.splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
        init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
        result = next((e for e in reversed(events) if e.get("type") == "result"), {})
        skills_used = [c["input"].get("skill") for e in events if e.get("type") == "assistant"
                       for c in e["message"]["content"] if c.get("type") == "tool_use" and c["name"] == "Skill"]
        final = result.get("result") or ""
        ok, why = load_grader(scenario)(final, repo)
        return {"with_skill": with_skill, "pass": ok, "why": why, "skills_used": skills_used,
                "model": init.get("model"), "claude_code": init.get("claude_code_version"),
                "exit": p.returncode, "secs": round(time.time() - start, 1), "final": final[:2000],
                "transcript": tname}


def load_grader(scenario: Path):
    spec = importlib.util.spec_from_file_location(f"grade_{scenario.name}", scenario / "grade.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.grade


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario")
    ap.add_argument("--n", type=int, default=3, help="sessions per arm")
    ap.add_argument("--model", help="pass --model to claude (default: Claude Code's default)")
    a = ap.parse_args()
    scenario = EVALS / a.scenario
    out = EVALS / "results" / f"{a.scenario}.jsonl"
    out.parent.mkdir(exist_ok=True)
    tally = {True: [0, 0], False: [0, 0]}
    for i in range(a.n):
        for with_skill in (True, False):  # interleaved arms
            r = session(scenario, with_skill, a.model)
            r.update(scenario=a.scenario, rep=i, t=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            with open(out, "a") as f:
                f.write(json.dumps(r) + "\n")
            tally[with_skill][0] += r["pass"]
            tally[with_skill][1] += 1
            arm = "with   " if with_skill else "without"
            print(f"{arm} rep {i}: {'PASS' if r['pass'] else 'fail'}  ({r['why']}; skills={r['skills_used']}, "
                  f"{r['secs']}s, exit {r['exit']})", flush=True)
    for with_skill in (True, False):
        k, n = tally[with_skill]
        print(f"{'with skill' if with_skill else 'without   '}: {k}/{n} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
