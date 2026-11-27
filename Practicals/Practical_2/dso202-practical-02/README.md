# DSO202 Practical 2: Persistent Storage and StatefulSets in Kubernetes

## Purpose

This repository builds a three-node kind cluster and works through Kubernetes'
persistent storage stack end to end: static PersistentVolumes, dynamic
provisioning via a StorageClass, a deliberately broken Deployment-with-shared-PVC
anti-pattern, and finally two StatefulSets — a small "webnote" service and a
real PostgreSQL 18 database. It fulfils DSO202 Practical 2.

## Software and image versions used

| Software | Version |
| --- | --- |
| Docker | 29.7.2 (Kali GNU/Linux Rolling) |
| kind | v0.32.0 |
| kubectl | v1.36.3 |
| Kubernetes (cluster) | v1.36.1 |
| local-path-provisioner | as shipped with kind v0.32.0 |
| nginx | 1.30-alpine, 1.31-alpine (Stage 6 rolling update) |
| busybox | 1.37 |
| postgres | 18-alpine (resolved to PostgreSQL 18.6) |

## Repository structure

```text
dso202-practical-02/
├── README.md
├── cluster/
│   └── kind-cluster.yaml
├── manifests/
│   ├── 00-namespace.yaml
│   ├── 01-quota-and-limits.yaml
│   ├── 02-storageclass-retain.yaml
│   ├── 03-pv-static.yaml
│   ├── 04-pvc-static.yaml
│   ├── 05-pod-static-writer.yaml
│   ├── 06-pvc-dynamic.yaml
│   ├── 07-pod-dynamic-writer.yaml
│   ├── 08-deployment-shared-pvc.yaml
│   ├── 09-service-webnote.yaml
│   ├── 10-statefulset-webnote.yaml
│   ├── 11-pod-client.yaml
│   ├── 12-secret-postgres.yaml
│   ├── 13-service-postgres.yaml
│   └── 14-statefulset-postgres.yaml
├── evidence/                      # command output for every step (*.txt)
│   └── screenshots/               # one PNG per evidence file, rendered from the .txt
├── scripts/
│   └── make-screenshots.py
└── report/
    └── practical-02-report.md
```

Every namespaced object in `manifests/` carries an explicit `namespace:`
field. The StorageClass (`02-storageclass-retain.yaml`) and the
PersistentVolume (`03-pv-static.yaml`) carry no `namespace:` field, because
both are cluster-scoped.

## Rebuilding from an empty machine

```bash
# 1. Create the host directory used by the static PV, BEFORE the cluster
#    exists (kind mounts it into a node at cluster-creation time).
mkdir -p /tmp/dso202-p2-storage

# 2. Create the three-node cluster
kind create cluster --config cluster/kind-cluster.yaml

# 3. Namespace, quota/limits, retaining StorageClass
kubectl apply -f manifests/00-namespace.yaml
kubectl config set-context --current --namespace=dso202-practical-02
kubectl apply -f manifests/01-quota-and-limits.yaml
kubectl apply -f manifests/02-storageclass-retain.yaml

# 4. Static provisioning walkthrough
kubectl apply -f manifests/03-pv-static.yaml
kubectl apply -f manifests/04-pvc-static.yaml
kubectl apply -f manifests/05-pod-static-writer.yaml

# 5. Dynamic provisioning walkthrough
kubectl apply -f manifests/06-pvc-dynamic.yaml
kubectl apply -f manifests/07-pod-dynamic-writer.yaml

# 6. The Deployment-with-shared-PVC anti-pattern (Stage 4). Deploy it,
#    record the three observations, then delete it again.
kubectl apply -f manifests/08-deployment-shared-pvc.yaml
kubectl delete -f manifests/08-deployment-shared-pvc.yaml

# 7. webnote StatefulSet (Service first, so per-Pod DNS exists immediately)
kubectl apply -f manifests/09-service-webnote.yaml
kubectl apply -f manifests/10-statefulset-webnote.yaml
kubectl apply -f manifests/11-pod-client.yaml

# 8. PostgreSQL StatefulSet
kubectl apply -f manifests/12-secret-postgres.yaml
kubectl apply -f manifests/13-service-postgres.yaml
kubectl apply -f manifests/14-statefulset-postgres.yaml

# 9. Verify
kubectl get all
kubectl get pv,pvc
```

## Screenshots

`evidence/screenshots/` holds a terminal-style PNG for each evidence file,
with the same name (for example `stage5-dns-headless.txt` becomes
`stage5-dns-headless.png`). They are generated from the recorded output in
`evidence/*.txt`, not retyped, and each image's footer names its source
file. A few files hold only command output with no recorded command line,
and those images are drawn without a prompt. `final-state-events.png` shows
the first 45 lines of the event log; the rest is in the `.txt` file. To
regenerate them (needs only Python 3 and Firefox, which is used headless):

```bash
python3 scripts/make-screenshots.py            # all
python3 scripts/make-screenshots.py stage5     # only names containing "stage5"
```

## A note on this machine's network path to Docker Hub

On this host, the kind node containers cannot resolve/reach some Docker Hub
CDN endpoints over IPv6 (`dial tcp [...]:443: connect: network is
unreachable`), the same fault recorded in the Practical 1 README/report. The
practical was completed by pulling every image on the host first (which
resolves over IPv4 successfully) and importing it directly into each node's
containerd via `docker save <image> | docker exec -i <node> ctr
--namespace=k8s.io images import -`. If this fault recurs, repeat that for
`nginx:1.30-alpine`, `nginx:1.31-alpine`, `busybox:1.37` and
`postgres:18-alpine` before applying the manifests that use them.

## Cleanup

```bash
# Capture evidence first - see evidence/ for what this practical captured.
kubectl exec postgres-0 -- pg_dump -U taskuser -d tasktracker > evidence/tasktracker-dump.sql

kubectl delete -f manifests/14-statefulset-postgres.yaml
kubectl delete -f manifests/10-statefulset-webnote.yaml
kubectl delete -f manifests/11-pod-client.yaml
kubectl delete -f manifests/05-pod-static-writer.yaml

# StatefulSet-generated PVCs are never removed by 'kubectl delete -f
# manifests/', because they were never declared in a manifest.
kubectl get pvc
kubectl delete pvc --all

# Reclaim the volumes left 'Released' by the Retain policy.
kubectl get pv
kubectl delete pv <name-of-each-released-pv>

kubectl config set-context --current --namespace=default
kind delete cluster --name dso202-p2

# Only after evidence has been captured and the report written.
rm -rf /tmp/dso202-p2-storage
```
