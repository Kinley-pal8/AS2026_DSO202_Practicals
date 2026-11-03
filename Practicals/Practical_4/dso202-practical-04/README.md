# DSO202 Practical 4: GitOps with Argo CD

## Purpose

This repository works through the GitOps and Argo CD lab on a three-node
kind cluster:

- install Argo CD and reach its API server;
- keep the desired state of a small web application in a public GitHub
  repository;
- register that repository as an Argo CD `Application` with automated sync,
  `prune` and `selfHeal`;
- run the guide's three experiments: scale the app by committing to Git,
  watch Argo CD undo a manual `kubectl scale`, and prune a Service whose
  manifest was deleted from Git (then restore it with `git revert`).

It fulfils DSO202 Practical 4.

## Software and image versions used

| Software | Version |
| --- | --- |
| Docker | 29.9.1 (Kali GNU/Linux Rolling) |
| kind | v0.32.0 |
| kubectl | v1.36.3 |
| Argo CD (server and CLI) | v3.5.7 (the `stable` manifest on the day of the run) |
| Kubernetes (cluster) | v1.36.1 (cluster `dso202-p4`, 3 nodes) |
| Images | `nginxdemos/hello:plain-text`, `busybox:1.37` (in-cluster checks only) |
| GitOps repository | https://github.com/Kinley-pal8/dso202-gitops-demo (public) |

## Repository structure

```text
dso202-practical-04/
├── README.md
├── cluster/
│   └── kind-cluster.yaml          # Practical 1 Listing 1, renamed to dso202-p4
├── argocd/
│   ├── install.yaml               # the stable install manifest as applied (v3.5.7)
│   └── argocd-app.yaml            # the Application (Module 5 Step 2)
├── gitops-repo/                   # copy of the GitHub repo's final contents
│   ├── git-log.txt
│   └── manifests/
│       ├── deployment.yaml        # replicas: 4 after Experiment 1
│       └── service.yaml           # restored by the revert in Experiment 3
├── evidence/                      # command output for every step (*.txt)
│   └── screenshots/               # one PNG per step, rendered from the .txt files
├── scripts/
│   └── make-screenshots.py
└── report/
    └── practical-04-report.md
```

The live desired state is the GitHub repository itself. `gitops-repo/` is
only a snapshot of it, for marking without network access. Its history is:

```text
41e2f57 Revert "Remove webapp-svc"
274dc64 Remove webapp-svc
6bf0dfc Scale webapp to 4 replicas
aa66bf3 Initial deployment with 2 replicas
d75a9b2 Initial commit
```

After the run, the repository's history was rewritten so that every commit
carries the student's own author details. The file contents did not change,
but the commit IDs did. The evidence keeps the IDs Argo CD actually synced
(`ecedf45`, `283f538`, `817c081`, `410d6d7`).
`evidence/note-git-history-rewrite.txt` maps each one to its current ID.

## Rebuilding from an empty machine

```bash
# 1. Cluster
kind create cluster --config cluster/kind-cluster.yaml

# 2. Argo CD. The ApplicationSet CRD is larger than client-side apply's
#    256 KiB annotation limit, so apply server-side (as Argo CD's docs do).
kubectl create namespace argocd
kubectl apply -n argocd --server-side --force-conflicts -f argocd/install.yaml
kubectl wait --for=condition=Ready pods --all -n argocd --timeout=300s

# 3. Access (separate terminal for the port-forward)
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath="{.data.password}" | base64 -d; echo
kubectl port-forward svc/argocd-server -n argocd 8080:443
argocd login localhost:8080 --username admin --insecure     # or https://localhost:8080 in a browser

# 4. Register the Application; Argo CD creates demo-app and syncs it
kubectl apply -f argocd/argocd-app.yaml
argocd app get my-webapp
kubectl get all -n demo-app
```

To repeat the experiments, fork or recreate the GitHub repository and change
`repoURL` in `argocd/argocd-app.yaml` to point at it.

## Screenshots

`evidence/screenshots/` holds a terminal-style PNG for each step. They are
generated from the recorded output in `evidence/*.txt`, not retyped, and
each image's footer names its source file. The Argo CD web UI was not used;
the `argocd` CLI talks to the same API server and its `app get`,
`app history` and `--refresh` give the same information as the UI's tree,
history panel and Refresh button. To regenerate them (needs only Python 3
and Firefox, which is used headless):

```bash
python3 scripts/make-screenshots.py          # all
python3 scripts/make-screenshots.py exp2     # only names containing "exp2"
```

## Notes on this machine

- **Separate cluster.** The guide says to reuse the `dso202` cluster, and its
  cleanup is `kind delete cluster --name dso202`. A cluster with that name
  already exists on this machine and was left untouched. This practical used
  its own cluster, `dso202-p4`, created from the Practical 1 listing.
- **Context isolation.** Every command ran against a dedicated kubeconfig
  that holds only `kind-dso202-p4`.
- **Repository name.** The guide creates `dso202-gitops-demo` but then clones
  and refers to `k8s-gitops-demo`. `dso202-gitops-demo` was used throughout.
- **Images pre-loaded.** As in earlier practicals, images were pulled on
  the host and imported into each node's containerd to avoid the Docker Hub
  IPv6 fault:
  `docker save <image> | docker exec -i <node> ctr --namespace=k8s.io images import -`
- **Host clock jump.** The host restarted overnight mid-practical and its
  clock moved back about 5.5 hours. Argo CD, CoreDNS, kube-proxy and kindnet
  each had to be restarted before the cluster worked again. See
  `evidence/incident-clock-jump-recovery.txt` and section 3.3 of the report.

## Cleanup

```bash
kubectl delete application my-webapp -n argocd
# Without the resources-finalizer, deleting the Application leaves its
# resources running, so remove the namespace as well:
kubectl delete namespace demo-app
argocd logout localhost:8080
kind delete cluster --name dso202-p4     # NOT dso202
```
