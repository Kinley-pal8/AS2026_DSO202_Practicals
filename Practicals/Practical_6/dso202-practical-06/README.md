# DSO202 Practical 6: Helm (Unit III 3.2)

## Purpose

This repository works through Unit III 3.2 (Helm) on a three-node kind
cluster:

- operate a published chart (podinfo) through its whole release lifecycle;
- write a `webapp` chart from scratch;
- render it per environment and study values precedence;
- break it on purpose to see which validation check catches which error;
- install it as dev and prod releases and exercise upgrade, rollback,
  `--rollback-on-failure`, `helm test`, server-side-apply drift, ownership
  refusal and an immutable-selector failure.

It fulfils DSO202 Practical 6.

The published guide (HackMD) currently ends partway through section 3.2.3.
Sections 3.2.4 to 3.2.8 (hooks, dependencies, CRDs, distribution, and the
`site` umbrella chart of Stage 8) are not published yet, so they are not
covered here. The behaviours the guide says "Stage 6" will demonstrate were
reproduced from its own descriptions and are labelled as lifecycle steps.

## Software and image versions used

| Software | Version |
| --- | --- |
| Docker | 29.9.1 (Kali GNU/Linux Rolling) |
| kind | v0.32.0 |
| kubectl | v1.36.3 |
| Helm | v4.3.1 (current patch release of the v4.3.0 line the guide was written against) |
| Kubernetes (cluster) | v1.36.1 (cluster `dso202-p6`, 3 nodes) |
| podinfo chart | 6.15.0 (pinned; 6.17.0 was the newest in the repository) |
| Images | `ghcr.io/stefanprodan/podinfo:6.15.0`, `nginx:1.30-alpine`, `busybox:1.37` |

## Repository structure

```text
dso202-practical-06/
├── README.md
├── cluster/
│   └── kind-cluster.yaml          # Practical 1 Listing 1, renamed to dso202-p6
├── dso202-helm-lab/               # the guide's lab directory
│   ├── environments/
│   │   ├── dev.yaml               # 1 replica, NodePort 30080
│   │   └── prod.yaml              # 3 replicas, larger resources
│   └── webapp/                    # the chart (Stages 2, 3 and 5)
│       ├── .helmignore
│       ├── Chart.yaml
│       ├── values.yaml
│       ├── values.schema.json
│       └── templates/
│           ├── _helpers.tpl
│           ├── configmap.yaml
│           ├── deployment.yaml
│           ├── service.yaml
│           ├── NOTES.txt
│           └── tests/
│               └── test-connection.yaml
├── evidence/                      # command output for every step (*.txt)
│   └── screenshots/               # one PNG per step, rendered from the .txt files
├── scripts/
│   └── make-screenshots.py
└── report/
    └── practical-06-report.md
```

Every chart file is byte-identical to the corresponding listing in the
guide. The rendered dev Deployment reproduces the guide's checksum,
`checksum/config: 534e2ce7…76034b4f88b`.

The chart's `charts/` directory is empty (the chart has no dependencies),
and git does not track empty directories. Recreate it with
`mkdir -p dso202-helm-lab/webapp/charts` if wanted. Helm does not need it.

## Rebuilding from an empty machine

```bash
# 1. Helm 4 (the guide's script installs to /usr/local/bin with sudo; this
#    run verified the official tarball's SHA-256 and installed to ~/.local/bin)
V=v4.3.1; F=helm-$V-linux-amd64.tar.gz
curl -fsSLO https://get.helm.sh/$F && curl -fsSLO https://get.helm.sh/$F.sha256sum
sha256sum -c $F.sha256sum && tar -xzf $F && install -m 0755 linux-amd64/helm ~/.local/bin/helm
grep -rs baltocdn /etc/apt/sources.list /etc/apt/sources.list.d/ || echo "no baltocdn source found"

# 2. Cluster (maps host port 30080 for the dev release's NodePort)
kind create cluster --config cluster/kind-cluster.yaml
cd dso202-helm-lab

# 3. Validate every environment before installing anything
for env in dev prod; do
  helm lint ./webapp -f environments/$env.yaml &&
  helm template webapp-$env ./webapp -f environments/$env.yaml > /dev/null &&
  echo "$env: ok"
done

# 4. Install / upgrade (idempotent)
helm upgrade --install webapp-dev  ./webapp -f environments/dev.yaml  -n dso202-dev  --create-namespace --wait
helm upgrade --install webapp-prod ./webapp -f environments/prod.yaml -n dso202-prod --create-namespace --wait

# 5. Verify
helm list -A
curl http://localhost:30080
helm test webapp-dev -n dso202-dev
helm test webapp-prod -n dso202-prod
```

## Screenshots

`evidence/screenshots/` holds a terminal-style PNG for each step. They are
generated from the recorded output in `evidence/*.txt`, not retyped, and
each image's footer names its source file. To regenerate them (needs only
Python 3 and Firefox, which is used headless):

```bash
python3 scripts/make-screenshots.py             # all
python3 scripts/make-screenshots.py lifecycle6  # only names containing "lifecycle6"
```

## Notes on this machine

- **Separate cluster.** A cluster named `dso202` already exists on this
  machine, built differently from Practical 1 (default node names, no port
  mapping). It was left untouched. This practical used its own cluster,
  `dso202-p6`, created from the Practical 1 listing.
- **Context isolation.** Every command ran against a dedicated kubeconfig
  that holds only `kind-dso202-p6`.
- **Images pre-loaded.** As in earlier practicals, images were pulled on
  the host and imported into each node's containerd to avoid the Docker Hub
  IPv6 fault:
  `docker save <image> | docker exec -i <node> ctr --namespace=k8s.io images import -`
- **The `podinfo` repository alias** remains in `~/.config/helm/repositories.yaml`.
  Remove it with `helm repo remove podinfo` if it is not wanted.

## Cleanup

```bash
helm uninstall webapp-dev  -n dso202-dev
helm uninstall webapp-prod -n dso202-prod
# Namespaces are not part of a release, and helm test Pods are hooks,
# not release objects: both survive uninstall.
kubectl delete namespace dso202-dev dso202-prod dso202-helm
kind delete cluster --name dso202-p6
```
