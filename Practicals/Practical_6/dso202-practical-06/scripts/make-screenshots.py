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
PROMPT_DIR = "~/Desktop/DSO202/Practicals/Practical_6/dso202-practical-06/dso202-helm-lab"

MAX_COLS = 180     # terminal width in characters before lines wrap
CHAR_W = 8.45      # px per character at 14px Hack
LINE_H = 19.9      # px per row (14px * 1.42)

# name -> (evidence file, [command substrings, in order], max output lines per block or None)
SHOTS = {
    # Stage 0 - cluster and Helm
    "stage0-cluster-create": ("stage0-cluster-create.txt", ["kind create cluster"], None),
    "stage0-nodes-ready": ("stage0-prepare.txt", ["current-context", "get nodes"], None),
    "stage0-helm-version-env": ("stage0-prepare.txt", ["baltocdn", "helm version", "helm env", "helm list -A"], None),
    # Stage 1 - podinfo
    "stage1-repo-search": ("stage1-podinfo-repo.txt", ["repo add", "repo update", "search repo podinfo", "--versions"], None),
    "stage1-show-chart-values": ("stage1-podinfo-repo.txt", ["show chart", "show values"], None),
    "stage1-install": ("stage1-podinfo-install.txt", ["helm install", "helm list -n", "helm list"], None),
    "stage1-objects-curl": ("stage1-podinfo-install.txt", ["kubectl get deploy,svc,pods", "port-forward", "curl"], None),
    "stage1-status": ("stage1-podinfo-inspect.txt", ["helm status"], None),
    "stage1-get-values-manifest": ("stage1-podinfo-inspect.txt", ["get values my-podinfo -n dso202-helm", "--all", "get manifest"], None),
    "stage1-release-record": ("stage1-podinfo-inspect.txt", ["--show-labels", "base64 -d"], None),
    "stage1-upgrade-values-lost": ("stage1-podinfo-upgrade-rollback.txt", ["helm upgrade", "get values", "jsonpath"], None),
    "stage1-reuse-values": ("stage1-podinfo-upgrade-rollback.txt", ["--reuse-values", "get values"], None),
    "stage1-rollback-history": ("stage1-podinfo-upgrade-rollback.txt", ["helm rollback", "helm history", "get values", "--revision 3", "get secrets"], None),
    "stage1-uninstall": ("stage1-podinfo-uninstall.txt", ["helm uninstall", "kubectl get all,secrets", "get namespace"], None),
    "stage1-oci": ("stage1-podinfo-uninstall.txt", ["oci://", "helm install my-podinfo oci", "helm list", "helm uninstall"], None),
    "stage1-uninstall-settled": ("stage1-podinfo-uninstall.txt", ["kubectl get all,secrets", "helm list -A"], None),
    # Stage 2 - chart structure
    "stage2-scaffold": ("stage2-scaffold-skeleton.txt", ["helm create", "find scaffold", "rm -rf"], None),
    "stage2-skeleton": ("stage2-scaffold-skeleton.txt", ["find webapp"], None),
    # Stage 3 - templates
    "stage3-tpl-control-structures": ("stage3-template-language.txt", ["helm template demo"], None),
    "stage3-tpl-whitespace": ("stage3-template-language.txt", ["cat -A"], None),
    "stage3-tpl-dash-join": ("stage3-template-language.txt", ["helm template demo", "--debug"], None),
    "stage3-tpl-template-vs-include": ("stage3-template-language.txt", ["grep -n template", "helm template demo", "grep -n include", "helm template demo"], None),
    "stage3-checksum-mismatch": ("stage3-checksum-mismatch.txt", ["-s templates/configmap.yaml", "grep checksum/config", "grep checksum/config", "grep checksum/config"], None),
    "stage3-render-dev": ("stage3-render.txt", ["--namespace dso202-dev"], None),
    "stage3-render-summary": ("stage3-render.txt", ["grep -E '^kind:", "checksum/config|image"], None),
    # Stage 4 - values precedence
    "stage4-set-precedence": ("stage4-values-precedence.txt", ["--set replicaCount=2", "--set replicaCount=2"], None),
    "stage4-layering": ("stage4-values-precedence.txt", ["environments/prod.yaml -s templates/service", "environments/prod.yaml -s templates/deployment",
                                                         "-f environments/prod.yaml -f environments/dev.yaml"], None),
    "stage4-set-vs-set-string": ("stage4-values-precedence.txt", ["--set 'podAnnotations", "--set-string"], None),
    "stage4-null-deletes": ("stage4-values-precedence.txt", ["resources.limits=null"], None),
    "stage4-bool-install-fails": ("stage4-values-precedence.txt", ["helm install", "--failed", "kubectl get deploy", "helm uninstall", "kubectl get deploy"], None),
    # Stage 5 - validation
    "stage5-failure1-required": ("stage5-failure1-required.txt", ["helm template", "helm lint ./webapp;", "--strict"], None),
    "stage5-failure2-indent": ("stage5-failure2-indent.txt", ["grep -n", "helm template", "--debug", "restored"], None),
    "stage5-failure3-float": ("stage5-failure3-float.txt", ["printf", "grep 'image:'"], None),
    "stage5-schema": ("stage5-schema.txt", ["jq", "tag-float", "replicaCount=three", "replicaCount=0", "--set-string"], None),
    "stage5-failure4-checks": ("stage5-failure4-unknown-field.txt", ["grep -n", "helm lint", "helm template", "--dry-run=server | head",
                                                                     "kubectl create namespace", "kubectl apply --dry-run=server"], None),
    "stage5-failure4-real-install": ("stage5-failure4-unknown-field.txt", ["helm install", "kubectl get deploy", "helm uninstall", "restored"], None),
    "stage5-all-environments-ok": ("stage5-all-environments-ok.txt", ["for env"], None),
    # 3.2.3 - release lifecycle
    "lifecycle1-install": ("lifecycle1-install-dev-prod.txt", ["webapp-dev ./webapp", "webapp-prod ./webapp", "helm list -A"], None),
    "lifecycle1-objects": ("lifecycle1-install-dev-prod.txt", ["-n dso202-dev -o wide", "-n dso202-prod -o wide"], None),
    "lifecycle1-curl-markers": ("lifecycle1-install-dev-prod.txt", ["curl", "metadata.labels", "metadata.annotations"], None),
    "lifecycle2-helm-test": ("lifecycle2-helm-test.txt", ["test webapp-dev", "test webapp-prod", "kubectl logs", "get pods"], None),
    "lifecycle3-checksum-rollout": ("lifecycle3-upgrade-rollback.txt", ["get pods", "checksum", "grep message", "helm upgrade", "checksum", "get pods", "curl"], None),
    "lifecycle3-rollback": ("lifecycle3-upgrade-rollback.txt", ["helm rollback", "curl", "helm history"], None),
    "lifecycle4-rollback-on-failure": ("lifecycle4-rollback-on-failure.txt", ["helm upgrade", "helm history", "get deploy", "get pods"], None),
    "lifecycle5-drift-conflict": ("lifecycle5-drift-ssa.txt", ["kubectl scale", "helm upgrade", "kubectl get deploy webapp-prod -n dso202-prod"], None),
    "lifecycle5-force-conflicts": ("lifecycle5-drift-ssa.txt", ["--force-conflicts", "kubectl get deploy", "helm history", "--show-managed-fields"], None),
    "lifecycle6-ownership-refused": ("lifecycle6-ownership-nodeport-selector.txt", ["kubectl create namespace", "create configmap", "helm install webapp-staging",
                                                                                     "helm list", "jsonpath='{.data}'"], None),
    "lifecycle6-nodeport-clash": ("lifecycle6-ownership-nodeport-selector.txt", ["helm install webapp-dev2"], None),
    "lifecycle6-rename-creates-new": ("lifecycle6-ownership-nodeport-selector.txt", ["nameOverride=site -s", "--set nameOverride=site", "what did the failed"], None),
    "lifecycle6-selector-outage": ("lifecycle6-ownership-nodeport-selector.txt", ["fullnameOverride=webapp-dev -s", "helm upgrade", "kubectl get deploy,svc,configmap",
                                                                                   "endpointslices", "curl -s -m 5"], None),
    "lifecycle6-recovery": ("lifecycle6-ownership-nodeport-selector.txt", ["helm rollback webapp-dev 3", "get svc", "endpointslices", "curl", "get configmap -n",
                                                                            "managed-by", "helm get manifest", "kubectl delete configmap"], None),
    "final-state-history": ("final-state.txt", ["helm list -A", "history webapp-dev", "history webapp-prod"], None),
    "final-state-objects": ("final-state.txt", ["-n dso202-dev", "-n dso202-prod", "get values"], None),
    "cleanup": ("cleanup.txt", ["uninstall webapp-dev", "uninstall webapp-prod", "helm list -A", "kubectl get all", "grep dso202",
                                "delete namespace", "get ns", "kind delete", "kind get"], None),
}

# Where a command repeats in one file, start picking after the first block
# whose command contains this substring (e.g. "after" vs "before" a change).
START_AFTER = {
    "stage1-uninstall-settled": "get namespace",
    "stage3-tpl-dash-join": "cat -A",
    "stage4-bool-install-fails": "resources.limits=null",
    "stage5-failure4-real-install": "kubectl apply --dry-run=server",
    "lifecycle6-selector-outage": "what did the failed",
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
