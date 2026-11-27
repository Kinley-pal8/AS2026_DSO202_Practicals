#!/usr/bin/env python3
"""Render the captured evidence/*.txt command output as terminal screenshots.

Practical 2's evidence files hold one step each: either a sequence of

    $ <command>
    <output...>

blocks, or (for a few files) only the output of a command that was not
recorded. Each file becomes one PNG under evidence/screenshots/ with the same
name, laid out like the Kali zsh terminal used in Practical 1 and rendered
with headless Firefox. Output-only files are drawn without a prompt line, so
no command is shown that was not actually recorded.

The images are renderings of the recorded output, not live screen grabs; a
small footer on each one names the evidence file it came from.

Usage:
    python3 scripts/make-screenshots.py             # all screenshots
    python3 scripts/make-screenshots.py stage5      # only names containing "stage5"
    python3 scripts/make-screenshots.py --no-footer
"""

import html
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
OUT = EVIDENCE / "screenshots"
PROMPT_DIR = "~/Desktop/DSO202/Practicals/Practical_2/dso202-practical-02"

MAX_COLS = 240     # terminal width in characters (the widest kubectl get pv rows fit unwrapped)
CHAR_W = 8.45      # px per character at 14px Hack
LINE_H = 19.9      # px per row (14px * 1.42)

# Long outputs are cut to this many lines per block (the rest stays in the .txt).
MAX_LINES = {"final-state-events": 45}

CSS = """
body { margin: 0; background: #1e1f29; }
pre { margin: 0; padding: 12px 16px 10px; font: 14px/1.42 'Hack', 'DejaVu Sans Mono', monospace;
      color: #d8dee9; white-space: pre-wrap; overflow-wrap: anywhere; }
.p1 { color: #3b8eea; } .user { color: #5fd7ff; font-weight: bold; } .path { color: #e5e5e5; font-weight: bold; }
.cmd { color: #e5e5e5; } .dollar { color: #3b8eea; font-weight: bold; }
.trim { color: #7f849c; font-style: italic; }
.foot { padding: 4px 16px 8px; font: 11px 'DejaVu Sans Mono', monospace; color: #6c7086; }
"""


def parse_blocks(path):
    """Return [(command, [output lines])] from an evidence file."""
    blocks, cur = [], None
    for line in path.read_text().splitlines():
        if line.startswith("$ "):
            cur = (line[2:], [])
            blocks.append(cur)
        elif not line.startswith("# "):
            if cur is None:  # output with no recorded command
                cur = (None, [])
                blocks.append(cur)
            cur[1].append(line)
    for _, out in blocks:  # drop the blank separator line(s) at the end of each block
        while out and not out[-1].strip():
            out.pop()
    return blocks


def prompt(cmd):
    e = html.escape
    return (f'<span class="p1">┌──(</span><span class="user">kp㉿kali</span><span class="p1">)-[</span>'
            f'<span class="path">{e(PROMPT_DIR)}</span><span class="p1">]</span>\n'
            f'<span class="p1">└─</span><span class="dollar">$</span> <span class="cmd">{e(cmd)}</span>')


def render_html(chosen, max_lines, source, footer):
    parts, plain = [], []
    for cmd, out in chosen:
        if max_lines and len(out) > max_lines:
            shown = out[:max_lines]
            trimmed = f'<span class="trim">... ({len(out) - max_lines} more lines in evidence/{source})</span>'
        else:
            shown, trimmed = out, None
        body = "\n".join(html.escape(l) for l in shown)
        head = [prompt(cmd)] if cmd is not None else []
        parts.append("\n".join(head + ([body] if shown else []) + ([trimmed] if trimmed else [])))
        # "┌──(kp㉿kali)-[...]" as it renders; ㉿ is a double-width glyph, hence the extra column.
        if cmd is not None:
            plain += ["┌──(kp㉿kali)-[" + PROMPT_DIR + "] ", "└─$ " + cmd]
        plain += shown + ([""] if trimmed else [])
    foot = f'<div class="foot">rendered from evidence/{html.escape(source)}</div>' if footer else ""
    doc = f"<!doctype html><meta charset='utf-8'><style>{CSS}</style><pre>{chr(10).join(parts)}</pre>{foot}"
    # Like a terminal: widen up to MAX_COLS, then wrap longer lines onto extra rows.
    cols = min(MAX_COLS, max(52, max(len(l) for l in plain)))
    # Browsers break wrapped lines at word boundaries, so allow one spare row each.
    rows = sum(1 if len(l) <= cols else -(-len(l) // cols) + 1 for l in plain)
    width = int(cols * CHAR_W) + 40
    height = int(rows * LINE_H) + 24 + (24 if footer else 0)
    return doc, width, height


def shoot(firefox, profile, html_file, png, width, height):
    subprocess.run([firefox, "--headless", "--no-remote", "--profile", profile,
                    "--window-size", f"{width},{height}", "--screenshot", str(png), html_file.as_uri()],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    footer = "--no-footer" not in sys.argv
    firefox = shutil.which("firefox")
    if not firefox:
        raise SystemExit("firefox is required (used headless to render the PNGs)")
    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(EVIDENCE.glob("*.txt"))
    names = [f.stem for f in files if not args or any(a in f.stem for a in args)]
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp, "profile")
        profile.mkdir()
        for name in names:
            source = name + ".txt"
            chosen = parse_blocks(EVIDENCE / source)
            doc, w, h = render_html(chosen, MAX_LINES.get(name), source, footer)
            page = Path(tmp, name + ".html")
            page.write_text(doc)
            shoot(firefox, str(profile), page, OUT / f"{name}.png", w, h)
            print(f"evidence/screenshots/{name}.png  ({w}x{h})")


if __name__ == "__main__":
    main()
