"""Regenerate docs/demo.svg from a REAL run in a temp git repo.

    uv run --no-project --with pytest python docs/demo.py

`exitproof` and `pytest` are shims on PATH that run this checkout's code with the current Python.
Long pytest failure bodies are cut to their summary lines and marked with [...].
"""
import html
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# no bytecode: a same-size edit within the same second would otherwise run the stale .pyc
ENV = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1"}
SCRIPT = [
    ("exitproof run -- pytest -q", None),
    ("exitproof check", None),
    ("perl -pi -e 's/a \\+ b/a - b/' calc.py", "# the agent edits calc.py..."),
    ("exitproof check", None),
    ("exitproof run -- pytest -q", None),
    ("exitproof check", None),
]


def capture() -> list[tuple[str, str]]:
    lines = []
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as bin_dir:
        # shims so every command runs exactly as displayed (and records `pytest -q`, not a local path)
        for name, target in (("exitproof", "-m exitproof"), ("pytest", "-m pytest -p no:cacheprovider")):
            shim = Path(bin_dir, name)
            shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" {target} "$@"\n')
            shim.chmod(0o755)
        env = {**ENV, "PATH": bin_dir + os.pathsep + ENV["PATH"]}
        subprocess.run(["git", "init", "-q"], cwd=d, check=True)
        Path(d, "calc.py").write_text("def add(a, b):\n    return a + b\n")
        Path(d, "test_calc.py").write_text(
            "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n\n"
            "def test_neg():\n    assert add(-1, -1) == -2\n")
        for cmd, comment in SCRIPT:
            if comment:
                lines.append(("comment", comment))
            lines.append(("cmd", cmd))
            p = subprocess.run(cmd, shell=True, cwd=d, env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, check=False)
            out = p.stdout.splitlines()
            if len(out) > 6:  # pytest failure body: keep the summary
                out = [out[0], "[...]"] + [ln for ln in out if ln.startswith("FAILED ")] + out[-2:]
            lines += [("out", ln) for ln in out]
    return lines


def svg(lines: list[tuple[str, str]]) -> str:
    lh, pad, w = 20, 16, 860
    h = pad * 2 + 28 + lh * len(lines)
    t, step, rows = 0.6, 0.35, []
    times = []
    for kind, _ in lines:
        t += 1.1 if kind in ("cmd", "comment") else step
        times.append(t)
    total = times[-1] + 4
    color = {"cmd": "#e5e7eb", "comment": "#6b7280"}
    for i, ((kind, text), at) in enumerate(zip(lines, times)):
        fill = color.get(kind, "#9ca3af")
        if text.startswith(("FAIL", "FAILED")) or "exit 1 |" in text:
            fill = "#f87171"
        elif text.startswith("ok ") or "exit 0 |" in text:
            fill = "#4ade80"
        shown = ("$ " + text) if kind == "cmd" else text
        pct = at / total * 100
        rows.append(
            f'<style>#l{i}{{animation:k{i} {total:.1f}s steps(1) infinite}}'
            f'@keyframes k{i}{{0%{{opacity:0}}{pct:.2f}%{{opacity:1}}100%{{opacity:1}}}}</style>'
            f'<text id="l{i}" x="{pad}" y="{pad + 40 + i * lh}" fill="{fill}">{html.escape(shown)}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="13">'
            f'<rect width="{w}" height="{h}" rx="10" fill="#111827"/>'
            '<circle cx="20" cy="18" r="5" fill="#ef4444"/><circle cx="38" cy="18" r="5" fill="#f59e0b"/>'
            '<circle cx="56" cy="18" r="5" fill="#22c55e"/>' + "".join(rows) + "</svg>\n")


if __name__ == "__main__":
    out = ROOT / "docs" / "demo.svg"
    out.write_text(svg(capture()))
    print(f"wrote {out}")
