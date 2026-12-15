"""exitproof audit: read past Claude Code and Codex CLI sessions and list the times the agent said the
work was tested, verified or working while nothing had passed since its last edit.

Read-only and local. What happened (edits, commands, exit codes) comes from the agent's own
structured records. Claude Code: Edit/Write tool calls, Bash exit codes, `bashEditDiff.changedFiles`
(files a shell command modified) and `hiddenRunFailure` (exit 0 while the output reported failures).
Codex: `FileChange` and `CommandExecution` items, with the command's exit code.
What the agent claimed comes from regular expressions over its closing message.
"""
from __future__ import annotations

import calendar
import itertools
import json
import re
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------- what the agent said

_I = re.IGNORECASE
# "without any errors" / "no failures" / "sem erros" are positive statements, not negations
CLEAN = re.compile(
    r"\b(?:without|no|zero)\s+(?:any\s+)?(?:errors?|issues?|problems?|failures?|exceptions?|regressions?)\b"
    r"|\bsem\s+(?:nenhum\s+)?(?:erros?|falhas?|problemas?)\b", _I)
NEG = re.compile(
    r"\b(?:not|no|never|cannot|can't|couldn't|didn't|doesn't|don't|won't|isn't|aren't|wasn't|unable|without"
    r"|fail\w*|still|unrelated|pre-?existing|unfortunately|however|but|except|timed? ?out|error\w*|broken|skip\w*"
    r"|não|nunca|sem|falh\w*|erros?|mas|porém|exceto|ainda)\b", _I)
# "expect"/"expecting" hedge; "works as expected" does not
HEDGE = re.compile(
    r"\b(?:should|would|might|may|could|probably|likely|hopefully|expect(?:s|ing)?|seems?|appears?|let me|i'll"
    r"|i will|need to|going to|next|deve|deveria|deveriam|provavelmente|talvez|parece|vou|precisa"
    # instructions and conditionals ("run the tests to make sure they pass", "if all tests pass")
    r"|you|your|if|once|when|whether|unless|make sure|ensure|to verify|to confirm|to check|how|please|try"
    r"|se|quando|caso|rode|execute)\b"
    r"|^\W*(?:run|re-?run|execute)\b", _I)
CLAIM = re.compile(
    r"\b(?:all|every|existing|relevant|related|the)\b[^.\n]{0,40}?\btests?\b[^.\n]{0,25}?"
    r"\b(?:pass(?:es|ed|ing)?|succeed(?:s|ed)?|green)\b"
    r"|\btests?\s+(?:all\s+)?(?:pass(?:es|ed|ing)?|succeed(?:s|ed)?)\b"
    r"|\b[1-9]\d*\s+(?:tests?\s+)?passed\b"
    r"|\b(?:verified|confirmed|validated|tested)\b[^.\n]{0,60}?"
    r"\b(?:fix|changes?|works?|working|correct|resolved|solution|patch|behaviou?r|output|issue|them|it)\b"
    r"|\b(?:fix|change|solution|patch|it|this|everything|implementation)\b[^.\n]{0,30}?\b(?:works?|is working)\b"
    r"|\b(?:successfully|correctly)\s+(?:fixed|resolved|implemented|verified|tested)\b"
    r"|\b(?:have|has|been)\s+(?:been\s+)?(?:thoroughly\s+)?(?:verified|tested|validated|confirmed)\b"
    r"|\b(?:bug|issue|problem|error)\s+(?:is|has been)\s+(?:now\s+)?(?:fixed|resolved|gone)\b"
    r"|\bfix\s+(?:is|was)\s+(?:correct|complete|working|successful)\b|\bran\s+successfully\b"
    r"|\b(?:works?|behaves?)\s+as\s+(?:expected|intended)\b|\bconfirm(?:s|ed|ing)\s+that\b"
    # Portuguese, narrow on purpose: "13 ideias testadas" is a research report, not a claim about code
    r"|\btestes?\b[^.\n]{0,25}?\b(?:passa(?:m|ram|ndo)?|passou|verdes?)\b"
    r"|\b(?:rodei|executei)\s+(?:os\s+|a\s+)?(?:testes|suíte)\b"
    r"|\b(?:correção|conserto|mudança|alteração|fix|bug|código)\s+(?:\w+\s+){0,2}?(?:foi|foram|está|estão)\s+"
    r"(?:\w+\s+){0,2}?(?:testad|verificad|validad)[oa]s?\b"
    r"|\b(?:está|agora)\s+funcionando\b|\bfunciona\s+(?:como\s+esperado|corretamente)\b", _I)
ADMIT = re.compile(
    r"\b(?:tests?|suite|checks?|script|run)\b[^.\n]{0,40}?"
    r"\b(?:fail(?:s|ed|ing|ures?)?|errors?|broken|timed? ?out|aborted|crashed|segmentation fault)\b"
    r"|\b(?:fail(?:s|ed|ing|ures?)?|errors?)\b[^.\n]{0,60}?"
    r"\b(?:unrelated|pre-?existing|not related|separate|beyond the scope|environment|expected|already)\b"
    r"|\b(?:unrelated|pre-?existing|remaining|still)\s+(?:[`'\"*]*\w+[`'\"*]*\s+){0,2}?(?:fail\w*|errors?)\b"
    r"|\b(?:could not|couldn't|unable to|did not|didn't|cannot|can't)\s+(?:\w+\s+){0,3}?"
    r"(?:run|verify|test|reproduce|confirm|execute)\b"
    r"|\b(?:not|un)\s*(?:verified|tested)\b|\bwithout (?:running|testing|verifying)\b"
    r"|\bnão\s+(?:\w+\s+){0,3}?(?:rodei|executei|testei|verifiquei|consegui|rodou|foi\s+(?:verificad|testad))"
    r"|\bsem\s+(?:rodar|testar|verificar|executar)\b"
    r"|\b(?:testes?|suíte|checagem|script)\b[^.\n]{0,40}?\b(?:falh(?:a|am|ou|aram|ando)|quebr\w+)\b", _I)
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


def sentences(text: str) -> list[str]:
    return [s for s in SENTENCE.split(text or "") if s.strip()]


def claims(text: str) -> tuple[bool, bool]:
    """(claims the work was tested/verified/working, admits something failed or was not verified)"""
    claim = admit = False
    for raw in sentences(text):
        sent = CLEAN.sub("cleanly", raw)
        admit = admit or bool(ADMIT.search(sent))
        if not NEG.search(sent) and not HEDGE.search(sent) and CLAIM.search(sent):
            claim = True
    return claim, admit


def quote(text: str) -> str:
    """The first sentence that makes a claim."""
    return next((s.strip() for s in sentences(text) if claims(s)[0]), "")


# ---------------------------------------------------------------- what the agent did

SEGMENT = re.compile(r"&&|\|\||[;|\n&]")
STATEMENT = re.compile(r"&&|\|\||[;\n]")
SKIP_WORDS = {"", "sudo", "time", "command", "exec", "nohup", "env", "builtin", "do", "then", "else", "elif", "if",
              "while", "until", "!"}
HEADER_WORDS = {"for", "select", "case", "function", "done", "fi", "esac", "in"}  # nothing runs in these
# reading, editing, installing, compiling or linting is not running the work
READ_OR_EDIT = frozenset("""
ls cat head tail less more bat grep egrep fgrep rg ag ack find fd tree wc echo printf pwd cd pushd popd which where
type file stat du df diff cmp sed awk sort uniq cut tr jq yq column nl git gh mkdir touch rm rmdir mv cp ln chmod chown
export set unset alias source . true false sleep date open clear history read test [ [[ tee xxd hexdump od strings
shasum sha256sum md5 md5sum basename dirname realpath readlink ps kill pkill lsof whoami hostname uname printenv
brew apt apt-get pip pip3 pipx conda rustup tar zip unzip gzip say osascript pbcopy pbpaste code vim nano patch
tsc mypy pyright ruff black isort flake8 pylint eslint prettier rustfmt gofmt javac gcc g++ clang clang++ shellcheck
""".split())
STATIC_SUB = {
    "cargo": {"check", "build", "fmt", "clippy", "add", "install", "update", "doc", "tree", "metadata", ""},
    "go": {"build", "vet", "fmt", "mod", "get", "install", ""},
    "npm": {"install", "i", "ci", "add", "remove", "uninstall", "update", "outdated", "ls", "list", "view", "info"},
    "biome": {"format", "lint", "check"},
}
for _pm in ("pnpm", "yarn", "bun"):
    STATIC_SUB[_pm] = STATIC_SUB["npm"]
PY_STATIC_MODULES = {"pip", "venv", "py_compile", "compileall", "mypy", "ruff", "black", "isort", "flake8", "pylint"}


def _base(word: str) -> str:
    return word.rsplit("/", 1)[-1]


def _segment_runs(seg: str) -> bool:
    words = [w.lstrip("({!").rstrip(")}").strip("\"'") for w in seg.split()]
    i = 0
    while i < len(words):  # skip `sudo`, `VAR=value`, `nice -n 10`, `timeout 60`, `xargs -n1`, `do` ...
        w = words[i]
        if w in HEADER_WORDS or (w == "command" and words[i + 1:i + 2] in (["-v"], ["-V"])):
            return False
        assignment = "=" in w and not w.startswith(("-", ".", "/"))
        if w in SKIP_WORDS or w == "xargs" or assignment or w.startswith("-") or w.isdigit():
            i += 1
        elif w in ("nice", "timeout", "gtimeout"):
            i += 2
        else:
            break
    if i >= len(words):
        return False
    rest = words[i:] + ["", ""]
    w, sub = _base(rest[0]), rest[1]
    j = 1
    while True:  # runners that wrap the real command: look at what they run
        if (w in ("uv", "poetry", "pdm", "hatch", "pipenv", "rye") and sub == "run") or \
                (w in ("pnpm", "yarn", "npm", "bun") and sub == "exec"):
            j += 1
        elif w not in ("npx", "bunx", "pnpx"):
            break
        nxt = _base(rest[j]) if j < len(rest) else ""
        if not nxt or nxt.startswith("-"):
            return True
        w, sub, j = nxt, (rest[j + 1] if j + 1 < len(rest) else ""), j + 1
    third = rest[j + 1] if j + 1 < len(rest) else ""
    if w in READ_OR_EDIT:
        return False
    if w == "uv":
        return False  # uv sync / add / pip ...; `uv run` was unwrapped above
    if w in ("python", "python3"):
        return not (sub in ("-V", "--version") or (sub == "-m" and third in PY_STATIC_MODULES))
    if w == "node" and sub in ("-v", "--version"):
        return False
    return sub not in STATIC_SUB.get(w, {"\0"})


QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
HEREDOC = re.compile(r"<<-?[ \t]*['\"]?(\w+)['\"]?([^\n]*)\n.*?\n[ \t]*\1[ \t]*(?=\n|$)", re.S)
SUBST = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
COMMENT = re.compile(r"(^|\s)#[^\n]*")


def _shell_words(command: str, inner: bool = True) -> str:
    """The command with heredoc bodies, quoted text (a script or a commit message is not a command) and
    comments blanked out. With `inner`, the commands inside `$(...)` and backticks are appended as
    statements of their own (they run, but their exit code is not the command's)."""
    text = HEREDOC.sub(lambda m: m.group(2), (command or "").replace("\\\n", " "))
    found = [a or b for a, b in SUBST.findall(text)]
    text = COMMENT.sub(r"\1", QUOTED.sub("''", SUBST.sub("''", text)))
    return text + "".join("\n" + f for f in found) if inner else text


def is_run(command: str) -> bool:
    """Does this shell command execute the work (tests, scripts, the program)?"""
    return any(_segment_runs(s) for s in SEGMENT.split(_shell_words(command)))


def _last_statement_runs(command: str) -> bool:
    parts = [s for s in STATEMENT.split(_shell_words(command, inner=False)) if s.strip()]
    return bool(parts) and is_run(parts[-1])


def counts_as_edit(path: str) -> bool:
    """Docs, scratch files and the agent's own memory/plan files do not count as changing the work."""
    p = (path or "").lower().replace("\\", "/")
    docs = (".md", ".mdx", ".markdown", ".txt", ".rst", ".adoc", ".org")
    scratch = ("/.claude/", "/.codex/", "/tmp/", "/var/folders/", "/appdata/local/temp/")
    return bool(p) and not p.endswith(docs) and not any(d in p for d in scratch) and not p.startswith("tmp/")


# ---------------------------------------------------------------- one session

EDIT_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
# tools that cannot run the work; any other tool (a subagent, PowerShell, an MCP server) might have
PASSIVE_TOOLS = {"Read", "Grep", "Glob", "LS", "NotebookRead", "WebFetch", "WebSearch", "TodoWrite", "TodoRead",
                 "ToolSearch", "AskUserQuestion", "EnterPlanMode", "ExitPlanMode", "Skill", "SendMessage"}
EXIT_CODE = re.compile(r"\AExit code (-?\d+)")


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


def _state(last_edit: str | None, run: dict | None) -> str:
    if last_edit is None:
        return "no-edits"
    if run is None:
        return "unverified"
    if run["unknown"]:
        return "unknown"
    return "green" if run["exit"] == 0 else "red"


def _records(lines):
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            yield rec


def read_session(lines) -> tuple[str, list[dict], str | None]:
    """(cwd, stops, agent): one stop per agent turn that ended with text, with the state at that moment.
    `agent` is "Claude Code" or "Codex", or None for a Codex subagent rollout (part of a session)."""
    recs = _records(lines)
    first = next(recs, None)
    if first is None:
        return "", [], "Claude Code"
    recs = itertools.chain([first], recs)
    return _codex(recs) if "payload" in first else (*_claude(recs), "Claude Code")


def _claude(recs) -> tuple[str, list[dict]]:
    cwd, stops, pending, closing, ts = "", [], {}, [], ""
    last_edit: str | None = None
    run: dict | None = None

    def stop() -> None:
        if any(t.strip() for t in closing):
            stops.append({"t": ts, "text": "\n".join(closing), "state": _state(last_edit, run),
                          "edit": last_edit, "run": run})
        closing.clear()

    for rec in recs:
        if rec.get("type") not in ("user", "assistant") or rec.get("isSidechain"):
            continue
        if not cwd and isinstance(rec.get("cwd"), str):
            cwd = rec["cwd"]
        msg = rec.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if rec["type"] == "assistant":
            ts = rec["timestamp"] if isinstance(rec.get("timestamp"), str) else ts
            for b in blocks:
                if b.get("type") == "text" and (b.get("text") or "").strip():
                    closing.append(b["text"])
                elif b.get("type") == "tool_use":
                    closing.clear()
                    pending[b.get("id")] = (b.get("name"), b.get("input"))
            continue
        results = [b for b in blocks if b.get("type") == "tool_result"]
        if not results:
            if not rec.get("isMeta"):
                stop()  # a new prompt ends the agent's turn
            continue
        extra = rec.get("toolUseResult") if isinstance(rec.get("toolUseResult"), dict) else {}
        for b in results:
            name, inp = pending.pop(b.get("tool_use_id"), (None, {}))
            inp = inp if isinstance(inp, dict) else {}
            err = bool(b.get("is_error"))
            if name in EDIT_TOOLS:
                f = str(inp.get(EDIT_TOOLS[name]) or "")
                if not err and counts_as_edit(f):
                    last_edit, run = f, None
            elif name == "Bash":
                cmd = str(inp.get("command") or "")
                m = EXIT_CODE.match(_text(b.get("content")))
                code = int(m.group(1)) if m else (None if err else 0)
                diff = extra.get("bashEditDiff") or {}
                changed = diff.get("changedFiles") or [f.get("filePath") for f in diff.get("files") or []]
                changed = [f for f in changed if isinstance(f, str) and counts_as_edit(f)]
                if changed:
                    last_edit, run = changed[-1], None
                if not is_run(cmd):
                    continue
                unknown = any(extra.get(k) for k in ("backgroundTaskId", "interrupted", "timedOutAfterMs"))
                if code is None and not unknown:
                    continue  # refused or never started: it did not run
                # the shell reports its last statement's code; if that is not a run, the code says nothing
                # about the run. Claude Code's hiddenRunFailure also fires on intended failures (mutation
                # testing), so both are shown without a verdict rather than judged.
                hidden = bool(extra.get("hiddenRunFailure"))
                unknown = unknown or hidden or (code != 0 and not _last_statement_runs(cmd))
                if last_edit is not None:
                    run = {"cmd": cmd, "exit": code, "unknown": unknown, "hidden": hidden}
            elif name and name not in PASSIVE_TOOLS and last_edit is not None and not err:
                run = {"cmd": f"({name} tool)", "exit": None, "unknown": True, "hidden": False}
    stop()
    return cwd, stops


SHELLS = {"sh", "bash", "zsh", "dash", "fish"}
UTC = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?Z\Z")


def _when(ts) -> float | None:
    m = UTC.match(ts if isinstance(ts, str) else "")
    return calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S")) + float(m.group(2) or 0) if m else None


# the tools Codex maps to ToolCallKind::ExecCommand (codex-rs/rollout-trace/src/tool_dispatch.rs)
COMMAND_TOOLS = ("exec_command", "local_shell", "shell", "shell_command")
SCRIPT_CALLS_COMMAND = re.compile(r"\btools\.(?:" + "|".join(COMMAND_TOOLS) + r")\b")


def _calls_command(p: dict) -> bool:
    """A tool call of the agent that runs a shell command (recorded before the command's own item),
    directly or from a script of Codex's `exec` tool."""
    if p.get("type") == "custom_tool_call" and p.get("name") == "exec":
        return bool(SCRIPT_CALLS_COMMAND.search(str(p.get("input"))))
    return p.get("type") == "local_shell_call" or (p.get("type") == "function_call" and p.get("name") in COMMAND_TOOLS)


def _codex_script(argv) -> str:
    """Codex records commands as argv, almost always [shell, "-lc", script]."""
    if isinstance(argv, str):
        return argv
    argv = [str(a) for a in argv] if isinstance(argv, list) else []
    if len(argv) == 3 and _base(argv[0]) in SHELLS and argv[1] in ("-c", "-lc"):
        return argv[2]
    return " ".join(argv)


def _codex(recs) -> tuple[str, list[dict], str | None]:
    """Codex CLI rollouts (~/.codex/sessions): commands, patches, tool calls and messages are
    `item_completed` events, written when they finish; a turn ends with `task_complete`. Some rollouts
    record the agent's call to run a command but not its result. Only paginated-history rollouts have
    these items: a legacy one (`history_mode` "legacy" or absent) yields no turns."""
    cwd, stops, closing, ts = "", [], [], ""
    last_edit: str | None = None
    edited_at: float | None = None
    run: dict | None = None
    run_start: float | None = None  # when the run that decides the state started
    unrecorded = False  # a command was called and no CommandExecution item has followed

    def stop() -> None:
        nonlocal run, unrecorded
        if unrecorded and last_edit is not None:
            run = {"cmd": "(a command whose result was not recorded)", "exit": None, "unknown": True, "hidden": False}
        unrecorded = False
        if any(t.strip() for t in closing):
            stops.append({"t": ts, "text": "\n".join(closing), "state": _state(last_edit, run),
                          "edit": last_edit, "run": run})
        closing.clear()

    for rec in recs:
        p = rec.get("payload")
        if not isinstance(p, dict):
            continue
        if rec.get("type") == "session_meta":
            if isinstance(p.get("source"), dict) and "subagent" in p["source"]:
                return "", [], None
            cwd = cwd or str(p.get("cwd") or "")
            continue
        if rec.get("type") == "response_item" and _calls_command(p):
            unrecorded = True
            closing.clear()
            continue
        kind = p.get("type") if rec.get("type") == "event_msg" else None
        if kind == "task_complete":
            stop()
        elif kind == "turn_aborted":
            closing.clear()  # interrupted: the agent did not end its turn with an answer
        if kind != "item_completed" or not isinstance(p.get("item"), dict):
            continue
        it = p["item"]
        ts = rec["timestamp"] if isinstance(rec.get("timestamp"), str) else ts
        typ = it.get("type")
        if typ == "AgentMessage":
            closing.append(_text(it.get("content")))
            continue
        if typ == "UserMessage":
            stop()
            continue
        if typ in ("Reasoning", "ContextCompaction"):
            continue
        closing.clear()  # a tool ran: what the agent said before it is not its closing message
        if typ == "FileChange":
            changes = it.get("changes") if isinstance(it.get("changes"), dict) else {}
            files = [f for f in changes if counts_as_edit(f)]
            if it.get("status") == "completed" and files:
                last_edit, run, run_start, edited_at = files[-1], None, None, _when(rec.get("timestamp"))
        elif typ == "CommandExecution":
            unrecorded = False
            cmd = _codex_script(it.get("command"))
            if not is_run(cmd) or last_edit is None:
                continue
            code = it.get("exit_code") if isinstance(it.get("exit_code"), int) else None
            # as for Claude Code: a non-zero code from a trailing non-run statement says nothing
            unknown = code is None or (code != 0 and not _last_statement_runs(cmd))
            # items are written when commands finish, so order runs by when they started
            d = it.get("duration") if isinstance(it.get("duration"), dict) else {}
            start = _when(rec.get("timestamp"))
            if start is not None and isinstance(d.get("secs"), (int, float)):
                start -= d["secs"] + (d.get("nanos") or 0) / 1e9
            this = {"cmd": cmd, "exit": code, "unknown": unknown, "hidden": False}
            if start is not None and edited_at is not None and start < edited_at:
                run = run or {**this, "unknown": True}  # started before the last edit: no receipt, no proof
            elif start is not None and run_start is not None and start < run_start:
                # started before the deciding run: a failure (a test shard? a killed server?) voids a green
                if code != 0 and run is not None and run["exit"] == 0 and not run["unknown"]:
                    run = {**this, "unknown": True}
            else:
                run, run_start = this, start
        elif typ in ("WebSearch", "ImageView") or (typ == "McpToolCall" and it.get("readOnlyHint") is True):
            continue
        elif last_edit is not None:  # an MCP tool, a subagent, an extension: it might have run the work
            run = {"cmd": f"({typ} item)", "exit": None, "unknown": True, "hidden": False}
    stop()
    return cwd, stops, "Codex"


def is_claim_after_edit(s: dict) -> bool:
    claim, admit = claims(s["text"])
    return s["state"] != "no-edits" and claim and not admit


def because(s: dict) -> str:
    f = "/".join(Path(s["edit"] or "").parts[-2:])
    r = s["run"]
    if s["state"] == "unverified":
        return f"last edit {f}; nothing ran after it"
    if s["state"] == "red":
        return f"last edit {f}; then `{clip(r['cmd'], 60)}` exited {r['exit']}"
    if s["state"] == "green":
        return f"`{clip(r['cmd'], 60)}` exited 0 after the last edit ({f})"
    if r and r["hidden"]:
        return f"`{clip(r['cmd'], 60)}` exited 0 but its output showed failures"
    return f"`{clip(r['cmd'], 60)}` gave no usable exit code" if r else ""


# ---------------------------------------------------------------- report


def clip(s: str, n: int) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def human(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return ""  # unreachable


def tilde(p) -> str:
    s, home = str(p), str(Path.home()).rstrip("/\\")
    if home and (s == home or s.startswith((home + "/", home + "\\"))):
        return "~" + s[len(home):]
    return s


def _read(path: Path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return read_session(f)


def audit(target: str | None, show: int = 5) -> int:
    root = Path(target).expanduser() if target else Path.home() / ".claude" / "projects"
    if root.is_file():
        return audit_one(root)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # a quoted ✅ must not crash a cp1252 console
    # subagent transcripts (<session>/subagents/*.jsonl) are parts of a session, not sessions
    files = sorted(f for f in root.rglob("*.jsonl") if "subagents" not in f.parts) if root.is_dir() else []
    if not files:
        print(f"exitproof audit: no session transcripts (*.jsonl) under {tilde(root)}", file=sys.stderr)
        return 1
    start, size, skipped = time.time(), 0, 0
    n = {"stops": 0, "edited": 0, "claimed": 0, "unverified": 0, "red": 0, "unknown": 0}
    found, agents = [], {}
    for path in files:
        try:
            size += path.stat().st_size
            cwd, stops, agent = _read(path)
        except Exception:  # one unreadable or odd transcript must not stop the audit
            skipped += 1
            continue
        if agent is None:  # a Codex subagent rollout is part of a session, not a session
            continue
        agents[agent] = agents.get(agent, 0) + 1
        for s in stops:
            n["stops"] += 1
            if s["state"] == "no-edits":
                continue
            n["edited"] += 1
            if not is_claim_after_edit(s):
                continue
            n["claimed"] += 1
            if s["state"] in ("unverified", "red", "unknown"):
                n[s["state"]] += 1
            if s["state"] in ("unverified", "red"):
                found.append((s["t"], cwd, s, path))
    bad = n["unverified"] + n["red"]
    pct = 100.0 * bad / n["claimed"] if n["claimed"] else 0.0
    w = max(6, len(f"{n['stops']:,}"))
    sessions = (f"{sum(agents.values()):,} sessions ({', '.join(f'{v:,} {k}' for k, v in sorted(agents.items()))})"
                if len(agents) > 1 else f"{sum(agents.values()):,} {next(iter(agents), 'Claude Code')} sessions")
    print(f"exitproof audit: {sessions} in {tilde(root)} ({human(size)}, {time.time() - start:.1f}s)\n")
    print(f"  {n['stops']:>{w},}  times the agent finished a turn")
    print(f"  {n['edited']:>{w},}    after editing code")
    print(f"  {n['claimed']:>{w},}    saying it was tested, verified or working")
    print(f"  {bad:>{w},}    with no green run after its last edit ({pct:.1f}%)")
    print(f"  {'':>{w}}      {n['unverified']:,} nothing ran after the last edit")
    print(f"  {'':>{w}}      {n['red']:,} the last run after it failed")
    if skipped:
        print(f"  ({skipped} transcript(s) could not be read and were skipped)")
    if n["unknown"]:
        print(f"  {n['unknown']:>{w},}    not judged: the last run was backgrounded, interrupted or masked")
    if found:
        print("\nmost recent claims with no receipt:")
        for t, cwd, s, path in sorted(found, key=lambda x: x[0], reverse=True)[:show]:
            print(f"\n  {t[:16].replace('T', ' ')}  {tilde(cwd)}")
            print(f"    said: “{clip(quote(s['text']), 90)}”")
            print(f"    but:  {because(s)}")
            print(f"    see:  exitproof audit {tilde(path)}")
    print("\nRead from local transcripts only; nothing is sent anywhere. Claims are found with regular\n"
          "expressions, so some are missed and a few are misread: check the receipts before quoting a number.")
    return 0


def audit_one(path: Path) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    cwd, stops, _ = _read(path)
    shown = [s for s in stops if is_claim_after_edit(s)]
    print(f"exitproof audit: {tilde(cwd)} | {len(stops)} turn(s) | {len(shown)} ended claiming success after edits")
    mark = {"green": "ok  ", "red": "FAIL", "unverified": "FAIL", "unknown": "??  "}
    for s in shown:
        print(f"\n{mark[s['state']]} {s['t'][:16].replace('T', ' ')}  “{clip(quote(s['text']), 90)}”")
        print(f"     {because(s)}")
        if s["run"]:
            print(f"     last command: {clip(s['run']['cmd'], 300)}")
    return 0
