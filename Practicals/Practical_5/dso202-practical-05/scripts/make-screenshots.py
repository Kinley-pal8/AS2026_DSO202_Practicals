#!/usr/bin/env python3
"""Render the captured evidence/*.txt command output as terminal screenshots.

Every evidence file is a sequence of blocks:

    $ <command>
    <output...>

Each SHOTS entry below picks blocks from one evidence file (by a substring of
the command), lays them out like the Kali zsh terminal used in Practical 1,
and saves a PNG under evidence/screenshots/ using headless Firefox.

The images are renderings of the recorded output, not live screen grabs; a
small footer on each one names the evidence file it came from.

Usage:
    python3 scripts/make-screenshots.py             # all screenshots
    python3 scripts/make-screenshots.py stage7      # only names containing "stage7"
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
PROMPT_DIR = "~/Desktop/DSO202/Practicals/Practical_5/dso202-practical-05"

MAX_COLS = 180     # terminal width in characters before lines wrap
CHAR_W = 8.45      # px per character at 14px Hack
LINE_H = 19.9      # px per row (14px * 1.42)

# name -> (evidence file, [command substrings, in order], max output lines per block or None)
SHOTS = {
    "stage0-versions": ("stage0-versions.txt", ["docker info", "kind version", "kubectl version"], None),
    "stage1-cluster-create": ("stage1-cluster-create.txt", ["kind create cluster"], None),
    "stage1-nodes-ready": ("stage1-cluster-check.txt", ["current-context", "cluster-info", "get nodes"], None),
    "stage1-kustomize-version": ("stage1-cluster-check.txt", ["version --client -o yaml"], None),
    "stage2-tree": ("stage2-tree.txt", ["tree"], None),
    "stage3-base-render": ("stage3-render-base.txt", ["kubectl kustomize examples/webapp/base"], None),
    "stage3-base-hash": ("stage3-render-base.txt", ["grep '^kind:'", "grep 'name: web-content'"], None),
    "stage4-diff-dev-prod": ("stage4-diff-dev-prod.txt", ["diff -u"], None),
    "stage5-dev-render": ("stage5-dev-render.txt", ["kubectl kustomize"], None),
    "stage5-dev-diff": ("stage5-dev-diff.txt", ["kubectl diff -k examples/webapp/overlays/dev ||", "exit code"], None),
    "stage5-dev-apply": ("stage5-dev-apply.txt", ["apply -k", "rollout status"], None),
    "stage5-dev-get-all": ("stage5-dev-get-all.txt", ["get all", "get configmap"], None),
    "stage6-port-conflict": ("stage6-dev-curl.txt", ["8080:80", "curl -s http://127.0.0.1:8080", "ss -ltnp", "docker ps"], None),
    "stage6-curl-dev": ("stage6-dev-curl.txt", ["18080:80", "curl -s http://127.0.0.1:18080"], None),
    "stage7-before": ("stage7-hash-rollout.txt", ["get configmap", "get pods", "get rs", "grep 'name: web-content'"], None),
    "stage7-new-hash-diff": ("stage7-hash-rollout.txt", ["grep '<h1>' examples", "grep 'name: web-content'", "kubectl diff"], None),
    "stage7-apply-rollout": ("stage7-hash-rollout.txt", ["apply -k", "rollout status"], None),
    "stage7-after": ("stage7-hash-rollout.txt", ["get configmap", "get pods", "get rs", "rollout history", "wget"], None),
    "stage7-after-settled": ("stage7-hash-rollout.txt", ["old pod gone", "jsonpath"], None),
    "stage8-apply-staging-prod": ("stage8-staging-prod.txt", ["diff -k examples/webapp/overlays/staging", "apply -k examples/webapp/overlays/staging",
                                                              "diff -k examples/webapp/overlays/prod", "apply -k examples/webapp/overlays/prod"], None),
    "stage8-replicas": ("stage8-staging-prod.txt", ["get deploy -A -l app.kubernetes.io/name=webapp", "get pods -A", "custom-columns"], None),
    "stage9-prod-patch": ("stage9-prod-patch.txt", ["cat ", "webapp-prod -o jsonpath", "webapp-dev -o jsonpath"], None),
    "stage9-prod-rendered": ("stage9-prod-patch.txt", ["kubectl kustomize"], None),
    "stage10-qa-attempt1-error": ("stage10-qa-attempts.txt", ["cat ", "kubectl kustomize"], None),
    "stage10-qa-attempt2-fixed": ("stage10-qa-attempts.txt", ["cat ", "kubectl kustomize"], None),
    "stage10-qa-tree-annotation": ("stage10-qa.txt", ["tree", "grep -n"], None),
    "stage10-qa-apply": ("stage10-qa.txt", ["diff -k", "apply -k", "rollout status"], None),
    "stage10-qa-deployment-yaml": ("stage10-qa.txt", ["-o yaml"], 22),
    "stage10-qa-get-all": ("stage10-qa.txt", ["get all", "wget"], None),
    "challenge-sandbox-names": ("challenge-sandbox.txt", ["grep -E"], None),
    "challenge-sandbox-live": ("challenge-sandbox.txt", ["apply -k", "rollout status", "get all,configmap", "endpointslices", "wget"], None),
    "final-state": ("final-state.txt", ["get deploy,svc,cm", "get pods -A"], None),
    "stage11-cleanup": ("stage11-cleanup.txt", ["delete -k", "delete -k", "delete -k", "delete -k", "delete -k", "grep 'webapp-'", "get ns", "kind delete", "kind get"], None),
}

# Where a command repeats in one file, start picking after the first block
# whose command contains this substring (e.g. "after" vs "before" a change).
START_AFTER = {
    "stage7-after": "rollout status",
    "stage10-qa-attempt2-fixed": "kubectl kustomize",
}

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
        elif cur is not None and not line.startswith("# "):
            cur[1].append(line)
    for _, out in blocks:  # drop the blank separator line(s) at the end of each block
        while out and not out[-1].strip():
            out.pop()
    return blocks


def pick(blocks, wanted, after=None):
    """Pick blocks in order, each matching the next substring, optionally after a marker block."""
    chosen, i = [], 0
    if after:
        i = next(n for n, (cmd, _) in enumerate(blocks) if after in cmd) + 1
    for needle in wanted:
        while i < len(blocks) and needle not in blocks[i][0]:
            i += 1
        if i == len(blocks):
            raise SystemExit(f"no block matching {needle!r}")
        chosen.append(blocks[i])
        i += 1
    return chosen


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
        parts.append(prompt(cmd) + ("\n" + body if shown else "") + ("\n" + trimmed if trimmed else ""))
        # "┌──(kp㉿kali)-[...]" as it renders; ㉿ is a double-width glyph, hence the extra column.
        plain += ["┌──(kp㉿kali)-[" + PROMPT_DIR + "] ", "└─$ " + cmd] + shown + ([""] if trimmed else [])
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
    names = [n for n in SHOTS if not args or any(a in n for a in args)]
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp, "profile")
        profile.mkdir()
        for name in names:
            source, wanted, max_lines = SHOTS[name]
            chosen = pick(parse_blocks(EVIDENCE / source), wanted, START_AFTER.get(name))
            doc, w, h = render_html(chosen, max_lines, source, footer)
            page = Path(tmp, name + ".html")
            page.write_text(doc)
            shoot(firefox, str(profile), page, OUT / f"{name}.png", w, h)
            print(f"evidence/screenshots/{name}.png  ({w}x{h})")


if __name__ == "__main__":
    main()
