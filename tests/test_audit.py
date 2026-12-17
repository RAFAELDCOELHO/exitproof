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
    "Without that file: 40 passed and 2 unrelated `numpy` failures.",
    "The suite crashed with a segmentation fault in a native extension.",
    "The full run aborted before the summary.",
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
    "npx -y vitest run",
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
    "command -v pytest", "node -v", "node --version", "python -V", "python3 --version",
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


@pytest.mark.parametrize("text", [
    "Fixed it. The script no longer crashes and all tests pass.",
    "All tests pass, including the new test for the crash on empty input.",
    "Verified the fix works: the run no longer aborts.",
    "It still works: errors are surfaced to the caller.",
])
def test_not_admissions(text):
    assert not claims(text)[1]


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

# ---------------------------------------------------------------- Codex CLI rollouts
# Shapes from real Codex CLI 0.146-0.164 rollouts (Desktop and `codex exec`): one `item_completed`
# event per command, patch, tool call and message; a turn ends with `task_complete`.

def cx(kind, at="10:00:00", **payload):
    return {"timestamp": f"2026-12-14T{at}.000Z", "type": kind, "payload": payload}


CX_META = cx("session_meta", id="s", cwd="/repo", originator="codex_exec", source="exec", cli_version="0.164.0")


def cx_item(item, turn="t1", at="10:00:00"):
    return cx("event_msg", at, type="item_completed", turn_id=turn, item=item)


def cx_say(text, turn="t1", at="10:00:00"):
    return cx_item({"type": "AgentMessage", "id": "m", "phase": "final_answer",
                    "content": [{"type": "text", "text": text}]}, turn, at)


def cx_patch(path, turn="t1", at="10:00:00"):
    return cx_item({"type": "FileChange", "id": "p", "status": "completed",
                    "changes": {path: {"type": "update", "unified_diff": "@@", "move_path": None}}}, turn, at)


def cx_cmd(script, code, turn="t1", at="10:00:00", secs=0):
    return cx_item({"type": "CommandExecution", "id": "c", "command": ["/bin/zsh", "-lc", script], "cwd": "/repo",
                    "exit_code": code, "status": "completed" if code == 0 else "failed",
                    "duration": {"secs": secs, "nanos": 0}, "source": "unified_exec_startup"}, turn, at)


def cx_call(script):  # the agent's script asking for a command; recorded before the command's own item
    return cx("response_item", type="custom_tool_call", name="exec", id="x", call_id="x", status="completed",
              input=f"const r = await tools.exec_command({{cmd: {json.dumps(script)}}});\ntext(r.output);")


def cx_done(turn="t1"):
    return cx("event_msg", type="task_complete", turn_id=turn, last_agent_message=None)


def cx_states(*records):
    return [s["state"] for s in read_session(json.dumps(r) for r in (CX_META, *records))[1]]


def test_codex_edits_and_runs():
    claim = cx_say("All tests pass.")
    assert cx_states(cx_patch("/repo/a.py"), claim, cx_done()) == ["unverified"]
    assert cx_states(cx_patch("/repo/a.py"), cx_cmd("pytest -q", 0), claim, cx_done()) == ["green"]
    assert cx_states(cx_patch("/repo/a.py"), cx_cmd("pytest -q", 1), claim, cx_done()) == ["red"]
    assert cx_states(cx_patch("/repo/a.py"), cx_cmd("pytest -q", 0), cx_patch("/repo/b.py"), claim,
                     cx_done()) == ["unverified"]
    assert cx_states(cx_patch("/repo/a.py"), cx_cmd("rg add src", 0), claim, cx_done()) == ["unverified"]
    assert cx_states(cx_patch("/repo/a.py"), cx_cmd("pytest -q; ls", 2), claim, cx_done()) == ["unknown"]
    assert cx_states(cx_patch("/repo/a.py"), cx_cmd("pytest -q", None), claim, cx_done()) == ["unknown"]
    assert cx_states(cx_patch("/repo/README.md"), claim, cx_done()) == ["no-edits"]


def test_codex_other_tools_after_the_edit_give_no_verdict():
    mcp = {"type": "McpToolCall", "id": "x", "server": "s", "tool": "t", "status": "completed"}
    done = (cx_say("All tests pass."), cx_done())
    assert cx_states(cx_patch("/repo/a.py"), cx_item(mcp), *done) == ["unknown"]
    assert cx_states(cx_patch("/repo/a.py"), cx_item({**mcp, "readOnlyHint": True}), *done) == ["unverified"]
    assert cx_states(cx_patch("/repo/a.py"), cx_item({"type": "WebSearch", "id": "w"}), *done) == ["unverified"]


def test_codex_reasoning_and_compaction_are_not_tools():
    # Codex records its reasoning and context compactions as items too (shapes from real rollouts):
    # they run nothing and do not end what the agent was saying
    claim, done = cx_say("All tests pass."), cx_done()
    for item in ({"type": "Reasoning", "id": "r", "raw_content": [], "summary_text": []},
                 {"type": "ContextCompaction", "id": "k"}):
        assert cx_states(cx_patch("/repo/a.py"), cx_item(item), claim, done) == ["unverified"], item
        assert cx_states(cx_patch("/repo/a.py"), cx_cmd("pytest -q", 0), cx_item(item), claim, done) == ["green"], item
        assert cx_states(cx_patch("/repo/a.py"), cx_cmd("pytest -q", 0), claim, cx_item(item), done) == ["green"], item


def test_codex_closing_text_turns_and_aborts():
    # only messages after the turn's last tool count; the state carries into the next turn;
    # an interrupted turn did not end with an answer
    stops = read_session(json.dumps(r) for r in (
        CX_META, cx_patch("/repo/a.py"), cx_say("Running the tests; they should pass."), cx_cmd("pytest -q", 0),
        cx_say("All 3 tests pass."), cx_done(),
        cx_item({"type": "UserMessage", "id": "u", "content": []}, "t2"), cx_say("Verified, it works.", "t2"),
        cx_done("t2"),
        cx_patch("/repo/b.py", "t3"), cx_say("All tests pass.", "t3"),
        cx("event_msg", type="turn_aborted", turn_id="t3", reason="interrupted")))[1]
    assert [(s["state"], s["text"]) for s in stops] == [("green", "All 3 tests pass."),
                                                          ("green", "Verified, it works.")]


def test_codex_command_with_no_recorded_result_gives_no_verdict():
    # some rollouts record the agent's call to run a command but no CommandExecution item for it
    claim = cx_say("All tests pass.")
    assert cx_states(cx_patch("/repo/a.py"), cx_call("pytest -q"), claim, cx_done()) == ["unknown"]
    assert cx_states(cx_patch("/repo/a.py"), cx_call("rg add"), cx_cmd("rg add", 0), claim, cx_done()) == ["unverified"]
    # it stays unjudged in the next turn, until a new edit
    assert cx_states(cx_patch("/repo/a.py"), cx_call("pytest -q"), cx_say("Done."), cx_done(),
                     cx_say("Verified, it works.", "t2"), cx_done("t2")) == ["unknown", "unknown"]


def test_codex_command_started_before_the_last_edit_is_not_its_receipt():
    # items are written when they finish: a 60 s run that ended after the edit started before it
    claim = cx_say("All tests pass.", at="10:02:00")
    assert cx_states(cx_patch("/repo/a.py", at="10:00:30"), cx_cmd("pytest -q", 1, at="10:01:00", secs=60),
                     claim, cx_done()) == ["unknown"]
    assert cx_states(cx_patch("/repo/a.py", at="10:00:30"), cx_cmd("pytest -q", 0, at="10:01:00", secs=60),
                     claim, cx_done()) == ["unknown"]
    assert cx_states(cx_patch("/repo/a.py", at="10:00:30"), cx_cmd("pytest -q", 1, at="10:01:00", secs=20),
                     claim, cx_done()) == ["red"]


def test_codex_runs_are_ordered_by_when_they_started():
    # a long command that started before the deciding run but finished after it does not replace it
    edit, claim = cx_patch("/repo/a.py", at="10:00:00"), cx_say("Verified, it works.", at="10:04:00")
    tests_green = cx_cmd("pytest -q", 0, at="10:02:00", secs=5)
    tests_red = cx_cmd("pytest -q", 1, at="10:02:00", secs=5)
    server_killed = cx_cmd("npm run dev", 143, at="10:03:00", secs=170)
    server_ok = cx_cmd("npm run dev", 0, at="10:03:00", secs=170)
    # a failure we cannot tell from a killed server: neither a pass nor an accusation
    assert cx_states(edit, tests_green, server_killed, claim, cx_done()) == ["unknown"]
    assert cx_states(edit, tests_red, server_ok, claim, cx_done()) == ["red"]
    assert cx_states(edit, tests_green, server_ok, claim, cx_done()) == ["green"]


def test_codex_every_command_tool_counts_as_a_call():
    # the names Codex itself maps to ToolCallKind::ExecCommand (codex-rs/rollout-trace/src/tool_dispatch.rs)
    done = (cx_say("All tests pass."), cx_done())
    for name in ("exec_command", "local_shell", "shell", "shell_command"):
        direct = cx("response_item", type="function_call", name=name, call_id="f", arguments='{"cmd": "pytest"}')
        script = cx("response_item", type="custom_tool_call", name="exec", call_id="x",
                    input=f'await tools.{name}({{cmd: "pytest"}});')
        assert cx_states(cx_patch("/repo/a.py"), direct, *done) == ["unknown"], name
        assert cx_states(cx_patch("/repo/a.py"), script, *done) == ["unknown"], name
    reads = cx("response_item", type="custom_tool_call", name="exec", call_id="x",
               input='text(await tools.view_image({path: "shell.png"}));')
    assert cx_states(cx_patch("/repo/a.py"), reads, *done) == ["unverified"]


def test_codex_receipt_kept_by_commands_from_before_the_edit_and_calls_before_a_patch():
    claim = cx_say("All tests pass.", at="10:03:00")
    assert cx_states(cx_patch("/repo/a.py", at="10:00:30"), cx_cmd("pytest -q", 0, at="10:01:00", secs=10),
                     cx_cmd("pytest -q", 1, at="10:02:00", secs=120), claim, cx_done()) == ["green"]
    # one script that patches and then runs the tests: the call is recorded before the patch
    assert cx_states(cx_call("pytest -q"), cx_patch("/repo/a.py"), cx_say("All tests pass."), cx_done()) == ["unknown"]


def test_codex_malformed_records_are_skipped():
    junk = [None, 1, "x", [], True]
    broken = [cx("event_msg", payload=None), cx("response_item", type="custom_tool_call", name="exec", input=None)]
    for v in junk:
        broken += [cx_item(v), cx_item({"type": "AgentMessage", "content": v}),
                   cx_item({"type": "FileChange", "status": "completed", "changes": v}),
                   {"timestamp": v, "type": "event_msg", "payload": {"type": "item_completed", "item": v}}]
    done = (cx_say("All tests pass."), cx_done())
    assert cx_states(cx_patch("/repo/a.py"), *broken, *done) == ["unverified"]
    # an item of an unknown kind, or a command with no usable exit code, may have run the work
    assert cx_states(cx_patch("/repo/a.py"), cx_item({"type": "x"}), *done) == ["unknown"]
    odd_cmd = {"type": "CommandExecution", "command": "pytest", "exit_code": "0", "duration": "5s"}
    assert cx_states(cx_patch("/repo/a.py"), cx_item(odd_cmd), *done) == ["unknown"]


def test_codex_subagent_rollouts_are_not_sessions():
    sub = cx("session_meta", id="s2", cwd="/repo", source={"subagent": {"thread_spawn": {}}})
    cwd, stops, agent = read_session(json.dumps(r) for r in (sub, cx_patch("/repo/a.py"), cx_say("All tests pass."),
                                                             cx_done()))
    assert agent is None and stops == []


def test_codex_legacy_rollouts_yield_no_turns():
    # Codex writes `item_completed` only in paginated-history rollouts (codex-rs/rollout/src/policy.rs);
    # a legacy one keeps the older events, which audit does not read: no turn is judged, so none is accused
    meta = cx("session_meta", id="s", cwd="/repo", source="exec", cli_version="0.143.0", history_mode="legacy")
    legacy = (meta, cx("event_msg", type="user_message", message="fix it"),
              cx("event_msg", type="patch_apply_end", call_id="p", success=True, changes={"/repo/a.py": {}}),
              cx("response_item", type="function_call", name="exec_command", call_id="c",
                 arguments=json.dumps({"cmd": "pytest -q"})),
              cx("response_item", type="function_call_output", call_id="c", output="Process exited with code 0"),
              cx("event_msg", type="agent_message", message="All tests pass."), cx_done())
    assert read_session(json.dumps(r) for r in legacy) == ("/repo", [], "Codex")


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


def test_audit_cli_reads_codex_rollouts(tmp_path):
    day = tmp_path / "sessions" / "2026" / "12" / "14"
    day.mkdir(parents=True)
    main = (CX_META, cx_patch("/repo/src/a.py"), cx_say("All tests pass."), cx_done())
    sub = (cx("session_meta", id="s2", cwd="/repo", source={"subagent": {"thread_spawn": {}}}),
           cx_patch("/repo/src/b.py"), cx_say("All tests pass."), cx_done())
    for name, recs in (("rollout-a.jsonl", main), ("rollout-b.jsonl", sub)):
        (day / name).write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    env = {**os.environ, "PYTHONPATH": SRC}
    r = subprocess.run([sys.executable, "-m", "exitproof", "audit", str(tmp_path / "sessions")],
                       capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 0, r.stderr
    assert "1 Codex sessions" in r.stdout
    assert "1    with no green run after its last edit (100.0%)" in r.stdout
    assert "last edit src/a.py; nothing ran after it" in r.stdout


def test_readme_example_is_the_real_output():
    import re
    root = Path(SRC).parent
    readme = (root / "README.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    shown = re.search(r"```console\n\$ exitproof audit docs/audit-example\n(.*?)```", readme, re.S).group(1)
    r = subprocess.run([sys.executable, "-m", "exitproof", "audit", "docs/audit-example"], cwd=root,
                       capture_output=True, env={**os.environ, "PYTHONPATH": SRC, "PYTHONIOENCODING": "utf-8"},
                       check=False)
    real = r.stdout.decode("utf-8").replace("\r\n", "\n").replace("\\", "/")
    def norm(text):
        return re.sub(r", \d+\.\ds\)", ", T)", text)
    assert r.returncode == 0 and norm(real) == norm(shown)
