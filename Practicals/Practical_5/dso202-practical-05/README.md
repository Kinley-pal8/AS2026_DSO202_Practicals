# DSO202 Practical 5: Kustomize on a kind Cluster

## Purpose

This repository builds a three-node kind cluster and uses Kustomize to deploy
one small NGINX web application to several environments (dev, staging,
prod, qa, plus a challenge `sandbox` overlay) from a single base. No base
Deployment or Service is copied. It covers the guide's full workflow:
render a base and its overlays, compare them, run render → diff → apply →
verify, observe ConfigMap hash-driven rollouts, patch with strategic merge
and JSON 6902, and apply a reference-aware `namePrefix`. It fulfils DSO202
Practical 5.

## Software and image versions used

| Software | Version |
| --- | --- |
| Docker | 29.9.1 (Kali GNU/Linux Rolling) |
| kind | v0.32.0 |
| kubectl | v1.36.3 |
| Kustomize (built into kubectl) | v5.8.1 |
| Kubernetes (cluster) | v1.36.1 |
| nginx | 1.30-alpine (base, dev, qa, sandbox), 1.31-alpine (staging, prod) |

## Repository structure

```text
dso202-practical-05/
├── README.md
├── cluster/
│   └── kind-cluster.yaml
├── examples/
│   └── webapp/
│       ├── base/
│       │   ├── deployment.yaml
│       │   ├── index.html
│       │   ├── kustomization.yaml
│       │   └── service.yaml
│       └── overlays/
│           ├── dev/        (index.html, kustomization.yaml, namespace.yaml)
│           ├── staging/    (index.html, kustomization.yaml, namespace.yaml)
│           ├── prod/       (index.html, kustomization.yaml, namespace.yaml, patch-resources.yaml)
│           ├── qa/         (index.html, kustomization.yaml, namespace.yaml, patch-annotation.yaml)
│           └── sandbox/    (index.html, kustomization.yaml, namespace.yaml) - challenge
├── evidence/
│   ├── rendered/           (rendered dev and prod output used for the diff)
│   └── screenshots/        (PNG per step, generated from the evidence text)
├── scripts/
│   └── make-screenshots.py
└── report/
    └── practical-05-report.md
```

## Screenshots

`evidence/screenshots/` holds one terminal-style PNG for each step. They are
generated from the recorded command output in `evidence/*.txt`, not
retyped, and each image's footer names its source file. To regenerate them
(needs only Python 3 and Firefox, which is used headless):

```bash
python3 scripts/make-screenshots.py            # all screenshots
python3 scripts/make-screenshots.py stage7     # only names containing "stage7"
python3 scripts/make-screenshots.py --no-footer
```

To add or change a screenshot, edit the `SHOTS` table at the top of the
script. Each entry names an evidence file and the commands to show.

| Overlay | Namespace | Replicas | Image | Extra |
| --- | --- | --- | --- | --- |
| dev | `webapp-dev` | 1 | nginx:1.30-alpine | – |
| staging | `webapp-staging` | 2 | nginx:1.31-alpine | – |
| prod | `webapp-prod` | 3 | nginx:1.31-alpine | strategic merge patch raising resources |
| qa | `webapp-qa` | 2 | nginx:1.30-alpine | JSON 6902 patch adding `training.example.com/owner: qa-team` |
| sandbox | `webapp-sandbox` | 1 | nginx:1.30-alpine | `namePrefix: sandbox-` (challenge) |

Note: `overlays/dev/index.html` is left at the "DEV v2" text from Step 7
(the ConfigMap hash exercise), so a fresh render of dev produces the
post-change hash `web-content-kg9fgb575f`.

## Rebuilding from an empty machine

```bash
# 1. Create the three-node cluster
kind create cluster --config cluster/kind-cluster.yaml
kubectl config use-context kind-dso202-p5

# 2. Render before applying anything
kubectl kustomize examples/webapp/base
kubectl kustomize examples/webapp/overlays/dev

# 3. For each overlay: render -> diff -> apply -> verify
for env in dev staging prod qa sandbox; do
  kubectl diff -k examples/webapp/overlays/$env || true
  kubectl apply -k examples/webapp/overlays/$env
done

# 4. Verify
kubectl get deploy -A -l app.kubernetes.io/name=webapp
kubectl get pods -A -l app.kubernetes.io/name=webapp -o wide

# 5. Test (local port 18080, see the note below)
kubectl port-forward -n webapp-dev service/webapp 18080:80 &
curl http://127.0.0.1:18080
```

`kubectl diff -k` reports `namespaces "webapp-<env>" not found` the first
time an overlay is diffed, because the server cannot dry-run objects into a
namespace that does not exist yet. Once the overlay has been applied, the
same command works and exits 0 when there is no drift.

## Notes on this machine

- **Port 8080 is taken.** The Practical 1 cluster (`dso202-control-plane`)
  publishes host port 8080 for its ingress, so the guide's
  `port-forward ... 8080:80` cannot bind, and `curl 127.0.0.1:8080` reaches
  the wrong nginx (404). Use local port 18080 instead.
- **Docker Hub over IPv6.** As in Practicals 1 and 2, the nginx images were
  pulled on the host and imported into every node's containerd before
  deploying:
  `docker save <image> | docker exec -i <node> ctr --namespace=k8s.io images import -`
- **Context isolation.** The practical ran against a dedicated kubeconfig for
  `kind-dso202-p5`, so no command could reach another cluster in the default
  kubeconfig.

## Cleanup

```bash
kubectl delete -k examples/webapp/overlays/dev
kubectl delete -k examples/webapp/overlays/staging
kubectl delete -k examples/webapp/overlays/prod
kubectl delete -k examples/webapp/overlays/qa
kubectl delete -k examples/webapp/overlays/sandbox
kubectl get ns | grep 'webapp-' || true

kind delete cluster --name dso202-p5
```
