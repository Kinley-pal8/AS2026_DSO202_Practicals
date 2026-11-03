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
    python3 scripts/make-screenshots.py exp2        # only names containing "exp2"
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
PROMPT_DIR = "~/Desktop/DSO202/Practicals/Practical_4/dso202-practical-04"

MAX_COLS = 180     # terminal width in characters before lines wrap
CHAR_W = 8.45      # px per character at 14px Hack
LINE_H = 19.9      # px per row (14px * 1.42)

# name -> (evidence file, [command substrings, in order], max output lines per block or None)
SHOTS = {
    "step0-versions": ("stage0-versions.txt", ["docker info"], None),
    "step1-cluster-create": ("step1-cluster-create.txt", ["kind create cluster", "current-context", "get nodes", "get nodes"], None),
    "step2-argocd-install-crd-error": ("step2-argocd-install.txt", ["kubectl apply -n argocd -f"], None),
    "step2-argocd-crd-missing": ("step2-argocd-install.txt", ["get crd", "applicationset-controller --tail"], None),
    "step2-argocd-server-side-fix": ("step2-argocd-install.txt", ["--server-side", "get crd", "rollout restart", "get pods -n argocd"], None),
    "step3-access-ui": ("step3-access-ui.txt", ["base64 -d", "port-forward", "curl -sk -o", "<title>", "argocd login"], None),
    "step3-argocd-cli": ("step3-access-ui.txt", ["argocd version", "get-user-info", "argocd app list"], None),
    "m5-step1-manifests": ("m5-step1-git-repo.txt", ["git clone", "ls -la", "cat manifests/deployment.yaml", "cat manifests/service.yaml"], None),
    "m5-step1-commit-push": ("m5-step1-git-repo.txt", ["git add", "git status", "git log --oneline -2", "origin/main"], None),
    "m5-step2-apply": ("m5-step2-application.txt", ["kubectl apply -f argocd", "get applications"], None),
    "m5-step2-synced": ("m5-step2-application.txt", ["get applications", "argocd app get my-webapp"], None),
    "m5-step2-resources": ("m5-step2-application.txt", ["get deploy,rs,pods,svc", "jsonpath='{.metadata.labels}", "curl-check"], None),
    "m5-exp1-commit-push": ("m5-step3-exp1-scale-via-git.txt", ["Sync Status|Health", "get pods", "sed -i", "diff", "commit -am", "push origin"], None),
    "m5-exp1-refresh-sync": ("m5-step3-exp1-scale-via-git.txt", ["Sync Status|Health", "--refresh", "rollout status", "app get my-webapp |", "get pods -n demo-app -o wide", "app history"], None),
    "m5-exp2-self-heal": ("m5-step4-exp2-self-heal.txt", ["get deploy", "kubectl scale", "get pods"], None),
    "m5-exp2-after": ("m5-step4-exp2-self-heal.txt", ["argocd app get", "app history", "get events"], None),
    "m5-exp3-prune": ("m5-step5-exp3-prune.txt", ["get svc,endpointslices", "git -C /home/kp/Desktop/dso202-gitops-demo rm", "commit -m", "push origin",
                                                  "--refresh", "app get my-webapp |", "get svc,endpointslices", "get deploy"], None),
    "m5-exp3-revert": ("m5-step5-exp3-prune.txt", ["revert", "log --oneline", "push origin", "--refresh", "app get my-webapp |",
                                                   "get svc,endpointslices", "curl-check", "app history"], None),
    "incident-argocd-pods": ("incident-clock-jump-recovery.txt", ["date -u", "get pods -n argocd", "reason=Failed", "delete pods --all", "get pods -n argocd"], None),
    "incident-coredns-tokens": ("incident-clock-jump-recovery.txt", ["jsonpath", "kube-dns", "logs -n kube-system -l k8s-app=kube-dns", "delete pods -n kube-system -l k8s-app=kube-dns",
                                                                    "rollout status deploy/coredns", "get pods -n kube-system -l"], None),
    "incident-kube-proxy-kindnet": ("incident-clock-jump-recovery.txt", ["grep -c Unauthorized", "k8s-app=kube-proxy", "app=kindnet", "rollout status ds", "grep -c Unauthorized", "get pods -n kube-system"], None),
    "final-state": ("final-state.txt", ["argocd app list", "jsonpath", "get all", "origin/main"], None),
    "step-cleanup": ("step-cleanup.txt", ["kind get clusters", "delete application", "get all", "delete namespace", "argocd logout", "kind delete", "kind get clusters"], None),
}

# Where a command repeats in one file, start picking after the first block
# whose command contains this substring.
START_AFTER = {
    "m5-step2-synced": "kubectl get applications",
    "m5-exp3-revert": "app history",
    "incident-coredns-tokens": "kubectl get pods -n argocd",
    "incident-kube-proxy-kindnet": "get pods -n kube-system -l k8s-app=kube-dns",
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
