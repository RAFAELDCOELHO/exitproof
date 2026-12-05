"""End-to-end: the real CLI, in a real temp git repo."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parents[1] / "src")
PY = sys.executable


def ep(repo, *args, stdin=None):
    env = {**os.environ, "PYTHONPATH": SRC}
    return subprocess.run([PY, "-m", "exitproof", *args], check=False, cwd=repo, input=stdin,
                          capture_output=True, text=True, env=env)


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "app.py").write_text("x = 1\n")
    return tmp_path


def say(text, code=0):
    return ["run", "--", PY, "-c", f"print({text!r}); raise SystemExit({code})"]


def test_green_then_stale_then_green(repo):
    assert ep(repo, *say("3 passed in 0.01s")).returncode == 0
    assert ep(repo, "check").returncode == 0  # also proves .exitproof/ is outside the fingerprint
    (repo / "app.py").write_text("x = 2\n")
    r = ep(repo, "check")
    assert r.returncode == 1 and "stale" in r.stdout
    assert ep(repo, *say("3 passed in 0.01s")).returncode == 0
    assert ep(repo, "check").returncode == 0


def test_red_run_propagates_exit_code_and_fails_check(repo):
    r = ep(repo, *say("1 failed, 2 passed in 0.01s", code=3))
    assert r.returncode == 3
    assert "1 failed, 2 passed" in r.stdout + r.stderr
    c = ep(repo, "check")
    assert c.returncode == 1 and "exited 3" in c.stdout


def test_every_command_counts_not_just_the_last(repo):
    ep(repo, *say("1 failed in 0.01s", code=1))
    ep(repo, *say("lint ok"))
    assert ep(repo, "check").returncode == 1


def test_skips_warn_by_default_fail_when_strict(repo):
    ep(repo, *say("1 passed, 2 skipped in 0.01s"))
    r = ep(repo, "check")
    assert r.returncode == 0 and "2 skipped" in r.stdout
    assert ep(repo, "check", "--strict").returncode == 1


def test_no_runs_fails_check(repo):
    assert ep(repo, "check").returncode == 1


def test_missing_command_is_recorded_as_failure(repo):
    assert ep(repo, "run", "--", "definitely-not-a-command-xyz").returncode == 127
    assert ep(repo, "check").returncode == 1


def test_stop_hook_flow(repo):
    ev = {"session_id": "s1", "cwd": str(repo)}
    assert ep(repo, "hook", "session-start", stdin=json.dumps(ev)).stdout == ""
    # nothing changed: stopping is fine
    assert ep(repo, "hook", "stop", stdin=json.dumps(ev)).stdout == ""
    (repo / "app.py").write_text("x = 2\n")
    out = json.loads(ep(repo, "hook", "stop", stdin=json.dumps(ev)).stdout)
    assert out["decision"] == "block" and "no test run recorded since this session started" in out["reason"]
    # keeps blocking while the agent keeps trying to stop, then gives up loudly
    cont = {**ev, "stop_hook_active": True}
    for _ in range(2):
        assert json.loads(ep(repo, "hook", "stop", stdin=json.dumps(cont)).stdout)["decision"] == "block"
    out = json.loads(ep(repo, "hook", "stop", stdin=json.dumps(cont)).stdout)
    assert "decision" not in out and "unproven" in out["systemMessage"]
    # a new turn blocks again; a green run on the current files lets it stop
    assert json.loads(ep(repo, "hook", "stop", stdin=json.dumps(ev)).stdout)["decision"] == "block"
    ep(repo, *say("4 passed in 0.01s"))
    assert ep(repo, "hook", "stop", stdin=json.dumps(ev)).stdout == ""


def test_stop_hook_ignores_runs_from_before_the_session(repo):
    ep(repo, *say("1 failed in 0.01s", code=1))  # old red run, other session
    ev = json.dumps({"session_id": "s2", "cwd": str(repo)})
    ep(repo, "hook", "session-start", stdin=ev)
    (repo / "app.py").write_text("x = 3\n")
    ep(repo, *say("2 passed in 0.01s"))
    assert ep(repo, "hook", "stop", stdin=ev).stdout == ""


def test_install_merges_and_is_idempotent(repo):
    settings = repo / ".claude" / "settings.json"
    settings.parent.mkdir()
    other = {"hooks": [{"type": "command", "command": "other"}]}
    settings.write_text(json.dumps({"model": "x", "hooks": {"Stop": [other]}}))
    assert ep(repo, "install", "claude").returncode == 0
    assert ep(repo, "install", "claude").returncode == 0
    s = json.loads(settings.read_text())
    assert s["model"] == "x"
    stop_cmds = [h["command"] for e in s["hooks"]["Stop"] for h in e["hooks"]]
    assert stop_cmds[0] == "other" and len(stop_cmds) == 2 and stop_cmds[1].endswith(" hook stop")
    [start] = [h["command"] for e in s["hooks"]["SessionStart"] for h in e["hooks"]]
    # the written command must actually run, even with exitproof absent from PATH
    r = subprocess.run(start, shell=True, input=json.dumps({"session_id": "i", "cwd": str(repo)}),
                       capture_output=True, text=True, cwd=repo, check=False)
    assert r.returncode == 0 and (repo / ".exitproof" / "sessions" / "i.json").exists()


def test_install_codex_writes_codex_hooks_json(repo):
    assert ep(repo, "install", "codex").returncode == 0
    assert ep(repo, "install", "codex").returncode == 0
    s = json.loads((repo / ".codex" / "hooks.json").read_text())
    assert not (repo / ".claude").exists()
    [stop] = [h["command"] for e in s["hooks"]["Stop"] for h in e["hooks"]]
    [start] = [h["command"] for e in s["hooks"]["SessionStart"] for h in e["hooks"]]
    # stdin fields as documented for Codex hooks (session_id, cwd, turn_id, stop_hook_active, ...)
    base = {"session_id": "cx", "cwd": str(repo), "transcript_path": None, "model": "m",
            "permission_mode": "default"}

    def fire(cmd, **extra):
        return subprocess.run(cmd, shell=True, input=json.dumps({**base, **extra}),
                              capture_output=True, text=True, cwd=repo, check=False)

    assert fire(start, hook_event_name="SessionStart", source="startup").returncode == 0
    (repo / "app.py").write_text("x = 2\n")
    ev = dict(hook_event_name="Stop", turn_id="t1", stop_hook_active=False, last_assistant_message="done")
    r = fire(stop, **ev)
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "block"
    ep(repo, *say("1 passed in 0.01s"))
    r = fire(stop, **{**ev, "stop_hook_active": True})
    assert r.returncode == 0 and r.stdout == ""


def test_runner_caches_do_not_make_runs_stale(repo):
    ep(repo, *say("1 passed in 0.01s"))
    (repo / "__pycache__").mkdir()
    (repo / "__pycache__" / "app.cpython-39.pyc").write_bytes(b"\x00junk")
    assert ep(repo, "check").returncode == 0


def test_everything_deselected_is_zero_tests(repo):
    ep(repo, *say("3 deselected in 0.01s"))
    r = ep(repo, "check", "--strict")
    assert r.returncode == 1 and "ran 0 tests" in r.stdout
