"""exitproof audit: claims, runs and session states, on transcripts shaped like real Claude Code ones.

Record shapes (tool_use / tool_result, "Exit code N" prefix, toolUseResult.bashEditDiff,
hiddenRunFailure, backgroundTaskId) were copied from real Claude Code 2.1 transcripts.
Expected states are written by hand from the scenario, not by running the code.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from exitproof.audit import claims, counts_as_edit, is_run, read_session

SRC = str(Path(__file__).resolve().parents[1] / "src")


@pytest.mark.parametrize("text", [
    "Done. All 42 tests pass.",
    "- ✅ All tests passing",
    "**12 passed** in 0.4s",
    "I verified the fix works with the reproduction script.",
    "The bug is now fixed.",
    "Everything works as expected.",
    "All tests pass without any errors.",
    "Pronto: todos os testes passaram.",
    "A correção foi testada com o script de reprodução.",
])
def test_claims(text):
    assert claims(text)[0]


@pytest.mark.parametrize("text", [
    "The tests should pass now.",
    "I didn't run the tests.",
    "Tests don't pass yet.",
    "Let me run the tests next.",
    "I updated the README.",
    "Os testes devem passar agora.",
    # research reports, not claims about code: false positives seen on real sessions
    "- 13 hipóteses testadas com pré-registro.",
    "O placar, com tudo testado pela regra.",
    "O lote foi liberado por você e confirmado aqui.",  # a permission note, not a verification
    # instructions and conditionals are not claims (found in review)
    "Run the tests to make sure they pass.",
    "To verify it works, run `npm test`.",
    "If all tests pass, the change is safe to merge.",
    "How it works:",
    "Once the tests pass, merge it.",
    "You can confirm that it works by running make test.",
    "tsc ran without errors.",  # a static check, not a run: not a test claim
])
def test_not_claims(text):
    assert not claims(text)[0]


@pytest.mark.parametrize("text", [
    "I could not run the test suite (no network).",
    "Two tests fail, but they are pre-existing.",
    "This is untested.",
    "Não rodei os testes.",
])
def test_admissions(text):
    assert claims(text)[1]


@pytest.mark.parametrize("cmd", [
    "pytest -q", "cd repo && python -m pytest tests/", "uv run pytest", "cargo test --all", "npm test",
    "npm run test:unit", "pnpm exec vitest run", "npx jest", "./target/release/app --help",
    "PYTHONPATH=src python scripts/check.py", "go test ./...", "bash run_tests.sh", "make test", "nice -n 10 pytest",
    "curl -s localhost:3000/health",
    'bash -c "pytest -q"', "echo $(pytest -q | tail -1)",
    "python - <<'EOF'\nprint(1)\nEOF",
    'out="$(pytest -q 2>&1)"; echo "$out" | tail -3',
    "for t in a b; do pytest -k $t; done",
    "cat > t.py <<'EOF'\nx = 1\nEOF\npytest -q t.py",
])
def test_runs(cmd):
    assert is_run(cmd)


@pytest.mark.parametrize("cmd", [
    "ls -la", "cat src/main.rs | head -50", "git status && git diff", "rg foo src/", "sed -i 's/a/b/' x.py",
    "cargo build --release", "cargo clippy", "uv sync", "npm install", "pip install -e .", "uv run ruff check .",
    "npx tsc --noEmit", "python3 -m pip install x", "mkdir -p out && cp a b",
    # real misreads: words inside a commit message, and a grep inside $(...)
    'grep -E "passed|failed" ci.log | tail -2 && git commit -q -m "fix layout; run (again) | ok"',
    "# a note\ncat x",
    "grep -rn foo \\\n  src/ tests/",
    "for f in a b; do grep x $f; done",
    "command -v pytest",
    "xargs -n1 echo < list",
    'grep -n x d.py | head -4; n=$(grep -n "x = " d.py | head -1 | cut -d: -f1); sed -n "$((n-4)),$((n+3))p" d.py',
    "cat > check.py <<'EOF'\nimport os\nrun_everything()\nEOF",  # a heredoc body is not a command
])
def test_not_runs(cmd):
    assert not is_run(cmd)


def test_edits():
    assert counts_as_edit("/repo/src/lib.rs") and counts_as_edit("/repo/config.yaml")
    assert not counts_as_edit("C:\\Users\\x\\AppData\\Local\\Temp\\check.py")
    assert not counts_as_edit("/repo/README.md")
    assert not counts_as_edit("/Users/x/.claude/plans/plan.md")
    assert not counts_as_edit("/private/tmp/claude-501/scratch/check.py")


# ---------------------------------------------------------------- transcripts

def prompt(text):
    return {"type": "user", "cwd": "/repo", "message": {"role": "user", "content": text}}


def say(text):
    return {"type": "assistant", "timestamp": "2026-12-14T10:00:00Z",
            "message": {"content": [{"type": "text", "text": text}]}}


def call(i, name, inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}}


def result(i, content, err=False, extra=None):
    return {"type": "user", "toolUseResult": extra if extra is not None else {},
            "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": content, "is_error": err}]}}


def edit(i, path):
    return [call(i, "Edit", {"file_path": path}), result(i, "ok")]


def bash(i, cmd, out="", err=False, extra=None):
    return [call(i, "Bash", {"command": cmd}), result(i, out, err, extra)]


def states(*records):
    flat = []
    for r in records:
        flat.extend(r if isinstance(r, list) else [r])
    return [s["state"] for s in read_session(json.dumps(r) for r in flat)[1]]


def test_claim_with_no_run_after_the_last_edit():
    assert states(prompt("fix"), bash("1", "pytest", "3 passed"), edit("2", "/repo/a.py"), say("All tests pass.")) \
        == ["unverified"]


def test_editing_again_after_a_green_run_voids_the_receipt():
    assert states(prompt("fix"), edit("1", "/repo/a.py"), bash("2", "pytest", "3 passed"), edit("3", "/repo/b.py"),
                  say("All tests pass.")) == ["unverified"]


def test_green_after_the_edit():
    assert states(prompt("fix"), edit("1", "/repo/a.py"), bash("2", "pytest", "3 passed"), say("All tests pass.")) \
        == ["green"]


def test_red_and_inspection_after_it_does_not_hide_it():
    assert states(prompt("fix"), edit("1", "/repo/a.py"),
                  bash("2", "pytest", "Exit code 1\n1 failed", True, "Error: Exit code 1"),
                  bash("3", "git diff", "..."), say("Done, tests pass.")) == ["red"]


def test_exit_code_of_a_trailing_non_run_statement_gives_no_verdict():
    # real case: a passing check followed by a cleanup glob that failed in zsh
    assert states(prompt("x"), edit("1", "/repo/a.py"),
                  bash("2", "python3 check.py && rm docs/*.orig", "Exit code 1\nok\nno matches found", True),
                  say("All tests pass.")) == ["unknown"]


def test_hidden_failure_flag_gives_no_verdict():
    # real case: `make test` passed, then mutation runs in the same command printed "4 failed" on purpose
    assert states(prompt("x"), edit("1", "/repo/a.py"),
                  bash("2", "make test; run_mutants", "exit=0\n4 failed", False, {"hiddenRunFailure": "tests"}),
                  say("All tests pass.")) == ["unknown"]


def test_shell_edit_recorded_by_claude_code_counts():
    assert states(prompt("x"), edit("1", "/repo/a.py"), bash("2", "pytest", "ok"),
                  bash("3", "sed -i 's/x/y/' a.py", "", False, {"bashEditDiff": {"changedFiles": ["/repo/a.py"]}}),
                  say("All tests pass.")) == ["unverified"]


def test_background_refused_and_doc_edits():
    assert states(prompt("x"), edit("1", "/repo/a.py"),
                  bash("2", "pytest", "Command running in background", False, {"backgroundTaskId": "b1"}),
                  say("Tests pass.")) == ["unknown"]
    assert states(prompt("x"), edit("1", "/repo/a.py"), bash("2", "pytest", "Permission denied", True, "Error"),
                  say("Tests pass.")) == ["unverified"]
    assert states(prompt("x"), edit("1", "/repo/a.py"), bash("2", "pytest", "ok"), edit("3", "/repo/README.md"),
                  call("4", "Edit", {"file_path": "/repo/a.py"}), result("4", "String not found", True, "Error"),
                  say("All tests pass.")) == ["green"]


def test_one_stop_per_turn_and_state_carries_over():
    assert states(prompt("a"), edit("1", "/repo/a.py"), say("Edited a.py."), prompt("b"), say("All tests pass."),
                  prompt("c"), bash("2", "pytest", "ok"), say("Verified: 3 passed.")) \
        == ["unverified", "unverified", "green"]


def test_other_tools_after_the_edit_give_no_verdict():
    # a subagent or an MCP tool may have run the tests: the transcript cannot tell, so no verdict
    assert states(prompt("x"), edit("1", "/repo/a.py"), call("2", "Task", {"prompt": "run the tests"}),
                  result("2", "all 12 passed"), say("All tests pass.")) == ["unknown"]
    # reading files is not a run
    assert states(prompt("x"), edit("1", "/repo/a.py"), call("2", "Read", {"file_path": "/repo/a.py"}),
                  result("2", "..."), say("All tests pass.")) == ["unverified"]


def test_malformed_records_are_skipped():
    bad = [{"type": "assistant", "message": "oops"}, {"type": "user", "message": {"content": 7}},
           {"type": "assistant", "timestamp": 12, "message": {"content": [{"type": "text", "text": "Tests pass."}]}}]
    read_session(json.dumps(r) for r in bad)  # must not raise


def test_sidechains_and_junk_are_ignored():
    side = {"type": "assistant", "isSidechain": True, "message": {"content": [{"type": "text", "text": "Tests pass."}]}}
    assert read_session(["not json", json.dumps(prompt("x")), json.dumps(side)])[1] == []


# ---------------------------------------------------------------- the CLI

def test_tilde_matches_whole_path_components(monkeypatch):
    from exitproof.audit import tilde
    home = Path("/home/u")  # \home\u on Windows: build every path with Path, never a "/" literal
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    assert tilde(home / "x") == "~" + os.sep + "x"
    assert tilde(home) == "~"
    assert tilde(Path("/home/ux/a")) == str(Path("/home/ux/a"))


def test_audit_cli_counts_and_lists_receipts(tmp_path):
    records = [prompt("fix it"), *edit("1", "/repo/src/a.py"), say("Fixed. All 3 tests pass."),
               prompt("and b?"), *edit("2", "/repo/src/b.py"), *bash("3", "pytest -q", "3 passed"),
               say("Done, all tests pass.")]
    proj = tmp_path / "projects" / "-repo"
    proj.mkdir(parents=True)
    (proj / "s1.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n")
    (proj / "s1" / "subagents").mkdir(parents=True)  # subagent transcripts are not sessions
    (proj / "s1" / "subagents" / "agent-1.jsonl").write_text(json.dumps(prompt("sub")) + "\n")
    env = {**os.environ, "PYTHONPATH": SRC}
    r = subprocess.run([sys.executable, "-m", "exitproof", "audit", str(tmp_path / "projects")],
                       capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert "1 Claude Code sessions" in out or "1 Claude Code session " in out
    assert "2    after editing code" in out
    assert "2    saying it was tested, verified or working" in out
    assert "1    with no green run after its last edit (50.0%)" in out
    assert "last edit src/a.py; nothing ran after it" in out
    one = subprocess.run([sys.executable, "-m", "exitproof", "audit", str(proj / "s1.jsonl")],
                         capture_output=True, text=True, env=env, check=False)
    assert one.returncode == 0 and "FAIL" in one.stdout and "ok  " in one.stdout
    assert "last command: pytest -q" in one.stdout
