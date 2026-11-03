# DSO202 Practical 6 Report

**Student:** Kinley Palden
**Date:** 03/11/2026

## 1. Objective

The purpose of this practical was to learn Helm as both a consumer and an
author of charts:

1. operate a published chart (podinfo) through its full release lifecycle;
2. write a chart (`webapp`) that renders the Practical 1 nginx page for any
   environment from one set of templates;
3. study how values from several sources are merged;
4. find out which validation check catches which class of error;
5. run the chart as real `dev` and `prod` releases: upgrade, roll back, test
   and recover them, including from failures caused on purpose.

This practical covers Unit III sections 3.2.1 to 3.2.3 (charts, releases
and repositories; templates and values; the release lifecycle), towards
Learning Outcome 8 and the Final Project item "Create Helm charts for
deploying the application to Kubernetes". The published guide currently
ends inside 3.2.3. Sections 3.2.4 to 3.2.8, including the `site` umbrella
chart of Stage 8, are not yet available and are not covered.

## 2. Environment

| Field | Value |
| --- | --- |
| Operating system | Kali GNU/Linux Rolling (kernel 7.1.5) |
| Docker version | 29.9.1 |
| kind version | v0.32.0 |
| kubectl version | v1.36.3 (client) |
| Helm version | v4.3.1 (Go 1.27.2, KubeClientVersion v1.37) |
| Cluster Kubernetes version | v1.36.1 (cluster `dso202-p6`, 3 nodes) |
| podinfo chart | 6.15.0 (pinned) |

```text
$ helm version
version.BuildInfo{Version:"v4.3.1", GitCommit:"c0d08d0d6d9424d4a14febb5e8a3e51b0dd00dff",
GitTreeState:"clean", GoVersion:"go1.27.2", KubeClientVersion:"v1.37"}
```

(`evidence/stage0-prepare.txt`)

The guide was written against Helm v4.3.0. v4.3.1, a patch release from
15 October 2026, was the current Helm 4 release on the day of this
practical and was used instead. No behaviour differed from the guide
because of it.

## 3. Procedure and Observations

### 3.1 Stage 0: Installing Helm and preparing the cluster

The guide's `get_helm.sh` script installs into `/usr/local/bin` with
`sudo`. Instead, the official release tarball was downloaded together with
its published checksum, verified with `sha256sum -c` (`OK`), and installed
into `~/.local/bin`, beside `kind`. No APT source refers to the retired
`baltocdn.com` mirror.

A `dso202` cluster already existed on this machine, but it had default node
names and no host port mapping, so it was not the Practical 1 build. It was
left untouched. A separate cluster, `dso202-p6`, was created from Practical
1's Listing 1 with only its name changed, so that host port 30080 reaches
the dev release's NodePort (`evidence/stage0-cluster-create.txt`).

```text
$ kubectl get nodes
NAME            STATUS   ROLES           AGE     VERSION
control-plane   Ready    control-plane   4m37s   v1.36.1
worker-node-1   Ready    <none>          4m21s   v1.36.1
worker-node-2   Ready    <none>          4m21s   v1.36.1

$ helm env | grep -E 'HELM_(NAMESPACE|MAX_HISTORY|REPOSITORY_CONFIG|REPOSITORY_CACHE|REGISTRY_CONFIG)='
HELM_MAX_HISTORY="10"
HELM_NAMESPACE="default"
HELM_REGISTRY_CONFIG="/home/kp/.config/helm/registry/config.json"
HELM_REPOSITORY_CACHE="/home/kp/.cache/helm/repository"
HELM_REPOSITORY_CONFIG="/home/kp/.config/helm/repositories.yaml"

$ helm list -A
NAME	NAMESPACE	REVISION	UPDATED	STATUS	CHART	APP VERSION
```

Checkpoint met: Helm reports v4.x, three nodes are `Ready`, and `helm list
-A` runs. (`evidence/stage0-prepare.txt`)

### 3.2 Stage 1: Consuming a published chart (podinfo)

**Find and read before installing.** After `helm repo add` and `helm repo
update`, the cached index already listed **6.17.0** as the newest podinfo
chart. The guide, written in September, says 6.15.0. This is exactly why
the install command pins `--version 6.15.0`: without the pin, the same
command would install different software a month later.
`helm show chart` confirmed `apiVersion: v1`, the legacy Helm 2 chart format
that Helm 4 still installs (`evidence/stage1-podinfo-repo.txt`).

**Install and reach the application.**

```text
$ helm install my-podinfo podinfo/podinfo --version 6.15.0 --namespace dso202-helm \
    --create-namespace --set replicaCount=2 --set ui.message='Hello from DSO202' --wait --timeout 3m
NAME: my-podinfo
NAMESPACE: dso202-helm
STATUS: deployed
REVISION: 1

$ helm list                     # current namespace is "default": headings only
NAME	NAMESPACE	REVISION	UPDATED	STATUS	CHART	APP VERSION

$ curl -s http://localhost:8080 | grep -E '"(version|message)"'      # via port-forward
  "version": "6.15.0",
  "message": "Hello from DSO202",
```

(`evidence/stage1-podinfo-install.txt`)

**The release record.** `helm get values` returned only the two user values,
and `--all` returned the full merged tree. The release itself is a Secret,
`sh.helm.release.v1.my-podinfo.v1`, of type `helm.sh/release.v1`. Decoding
it (base64, base64 again, then gunzip) showed the values stored in the
cluster and `"apply_method": "ssa"`
(`evidence/stage1-podinfo-inspect.txt`):

```json
{ "name": "my-podinfo", "namespace": "dso202-helm", "version": 1, "status": "deployed",
  "apply_method": "ssa", "values": { "replicaCount": 2, "ui": { "message": "Hello from DSO202" } } }
```

**Values lost on upgrade.** Upgrading with only `--set ui.color='#2e7d32'`
succeeded, but it silently discarded both install-time values.
`helm get values` showed only `ui.color`, and the Deployment dropped from 2
replicas to **1**. Repeating with `--reuse-values` merged the old and new
values back together (`evidence/stage1-podinfo-upgrade-rollback.txt`).

**Rollback appends.** `helm rollback my-podinfo 1` produced revision **4**
("Rollback to 1"). Revisions 2 and 3 were kept, and `helm get values
--revision 3` still returned that revision's values. One release Secret
existed per revision (`.v1` to `.v4`).

```text
REVISION  UPDATED                   STATUS      CHART           APP VERSION  DESCRIPTION
1         Tue Nov  3 15:30:59 2026  superseded  podinfo-6.15.0  6.15.0       Install complete
2         Tue Nov  3 15:31:24 2026  superseded  podinfo-6.15.0  6.15.0       Upgrade complete
3         Tue Nov  3 15:31:24 2026  superseded  podinfo-6.15.0  6.15.0       Upgrade complete
4         Tue Nov  3 15:31:25 2026  deployed    podinfo-6.15.0  6.15.0       Rollback to 1
```

**Uninstall.** `helm uninstall` removed the objects and every release
Secret, but the `dso202-helm` namespace stayed `Active`, because
`--create-namespace` does not make the namespace part of the release. One
difference from the guide: immediately after the uninstall, `kubectl get
all` still listed eight Pods in `Terminating`, not "No resources found".
Uninstall does not wait for Pods to terminate, and the three upgrades had
run seconds apart without `--wait`, so Pods from three ReplicaSets were
shutting down together. A few seconds later the namespace was empty
(`evidence/stage1-podinfo-uninstall.txt`).

**OCI.** The same chart installed straight from
`oci://ghcr.io/stefanprodan/charts/podinfo`, with no `repo add` or `repo
update`. Helm printed the artifact's digest
`sha256:ff3d3e14728f75476ed4d43c14f80d52d81d36bc16906843463d464c6146f0d8`,
which pins the exact content rather than a movable tag.

### 3.3 Stage 2: Chart structure and the `webapp` skeleton

`helm create scaffold` produced the Helm 4 layout, including
`templates/httproute.yaml` for the Gateway API alongside `ingress.yaml`.
It was read and then deleted. The `webapp` skeleton (`Chart.yaml`,
`values.yaml`, `.helmignore`, `templates/tests/`, `charts/`) was then
created. `Chart.yaml` sets `version: 0.1.0` (the chart) apart from
`appVersion: "1.30-alpine"` (the application, quoted so YAML keeps it a
string) and `kubeVersion: ">=1.30.0-0"`
(`evidence/stage2-scaffold-skeleton.txt`).

### 3.4 Stage 3: Templates

**The template language.** A throwaway `tpl-demo` chart reproduced every
example in 3.2.2.1 exactly (`evidence/stage3-template-language.txt`):

- `default` filled the missing key `app.region` with `"ap-south-1"`;
- `with` changed dot, so `$.Release.Name` was needed inside it;
- `range` printed `CACHE_TTL` before `LOG_LEVEL`, because map keys are
  visited in sorted order;
- without `{{-`, an `if`/`end` pair left blank lines containing only
  spaces (`  $` under `cat -A`);
- a misplaced `-}}` joined two lines into `first: orderssecond: "2"`, a YAML
  parse error at `line 6`;
- piping `template` failed with `wrong type for value; expected string; got
  common.Values` at `demo.yaml:6:43`, while `include` rendered correctly.

**The `webapp` templates.** `_helpers.tpl`, `configmap.yaml`,
`deployment.yaml`, `service.yaml`, `NOTES.txt` and
`tests/test-connection.yaml` were written exactly as listed. The dev render
(`evidence/stage3-render.txt`) confirmed each of the guide's observations:

```text
$ helm template webapp-dev ./webapp -f environments/dev.yaml --namespace dso202-dev \
    | grep -E '^kind:|^# Source|helm.sh/hook:'
# Source: webapp/templates/configmap.yaml
kind: ConfigMap
# Source: webapp/templates/service.yaml
kind: Service
# Source: webapp/templates/deployment.yaml
kind: Deployment
# Source: webapp/templates/tests/test-connection.yaml
kind: Pod
    helm.sh/hook: test

$ ... | grep -E 'checksum/config|image:|^  name:'
  name: webapp-dev
        checksum/config: 534e2ce7205f6f1d2d13203ea2dbd1ec7235d260e43331302152c76034b4f88b
          image: "nginx:1.30-alpine"
```

1. Objects are ordered by kind (ConfigMap, Service, Deployment, then the
   test Pod), not by file name.
2. Every object is named `webapp-dev`, because the release name already
   contains the chart name.
3. `toYaml` printed `limits` before `requests`.
4. The image tag fell back to `appVersion`.
5. The checksum matches the guide's `534e2ce7…` exactly. The first render
   did not match, which Section 5 explains
   (`evidence/stage3-checksum-mismatch.txt`).

### 3.5 Stage 4: Values precedence

All results are in `evidence/stage4-values-precedence.txt`.

| Command | Result | Rule shown |
| --- | --- | --- |
| `-f dev.yaml --set replicaCount=2` | `replicas: 2` | `--set` beats `-f` |
| `--set replicaCount=2 -f dev.yaml` (flag written first) | `replicas: 2` | …regardless of position |
| `-f dev.yaml -f prod.yaml` | `type: NodePort`, `nodePort: 30080`, `environment: "prod"`, `replicas: 3` | prod never mentions `service`, so dev's NodePort leaks into prod |
| `-f prod.yaml -f dev.yaml` | `environment: "dev"`, `replicas: 1`, `cpu: 500m` / `100m` | dev never mentions `resources`, so prod's CPU leaks into dev |
| `--set 'podAnnotations.prometheus\.io/scrape=true'` | `prometheus.io/scrape: true` | `--set` converts `true` to a boolean |
| `--set-string '…=true'` | `prometheus.io/scrape: "true"` | forced string |
| `--set resources.limits=null` | only `requests` remains | `null` deletes a default |

The guide says the boolean annotation fails only at the API server, and
that was confirmed with a real install:

```text
Error: INSTALLATION FAILED: server-side apply failed for object dso202-dev/webapp-dev apps/v1, Kind=Deployment:
... .spec.template.metadata.annotations.prometheus.io/scrape: expected string, got &value.valueUnstructured{Value:true}

$ helm list -n dso202-dev --failed
webapp-dev   dso202-dev   1   ...   failed   webapp-0.1.0   1.30-alpine

$ kubectl get deploy,svc,configmap -n dso202-dev
service/webapp-dev   NodePort   10.96.24.36   <none>   80:30080/TCP   0s
configmap/webapp-dev 1          0s
```

The failure left a **partial release**: the ConfigMap and Service had
already been applied when the Deployment was rejected. `helm uninstall`
removed them. (Helm 4 has no `helm list -a`: it lists releases in every
status by default and filters with `--failed`, `--pending` and so on.)

### 3.6 Stage 5: Validating charts before installation

**Failure 1: missing required value.** `helm template webapp-dev ./webapp`
stopped with the chart's own message, `page.environment must be set (dev,
staging or prod)`. The reported location was `tests/test-connection.yaml`,
not the helper that holds the `required` call. Both `helm lint` and `helm
lint --strict` printed the warning ten times and still exited **0**
(`evidence/stage5-failure1-required.txt`).

**Failure 2: indentation.** Replacing `{{- toYaml .Values.resources |
nindent 12 }}` with `{{ toYaml .Values.resources }}` gave `YAML parse
error ... line 59: mapping values are not allowed in this context`.
`--debug` showed why: only the first line, `limits:`, kept the template's
indentation, and `cpu: 200m` and the lines after it started at column 0
(`evidence/stage5-failure2-indent.txt`).

**Failure 3: number in place of a string.** A values file with
`tag: 1.30` rendered `image: "nginx:1.3"` without any warning
(`evidence/stage5-failure3-float.txt`).

**The fix: `values.schema.json`.** With the schema in place, each bad
input failed before rendering, with a precise message
(`evidence/stage5-schema.txt`):

```text
- at '/image/tag': got number, want string
- at '/replicaCount': got string, want integer
- at '/service/type': value must be one of 'ClusterIP', 'NodePort'
- at '/page/environment': value must be one of '', 'dev', 'staging', 'prod'
- at '/replicaCount': minimum: got 0, want 1
```

All three violations of the last command were reported at once. Their
order changed between five identical runs, so the order in the guide's
listing has no meaning. A genuine string (`--set-string image.tag=1.30`)
rendered `nginx:1.30` as expected.

**Failure 4: misspelt Kubernetes field (`replica:`).**
(`evidence/stage5-failure4-unknown-field.txt`)

| Check | Result |
| --- | --- |
| `helm lint` | `1 chart(s) linted, 0 chart(s) failed` |
| `helm template` | exit code 0 |
| `helm install --dry-run=server` | `STATUS: pending-install`, `DESCRIPTION: Dry run complete` |
| `helm template … --skip-tests \| kubectl apply --dry-run=server -f -` | ConfigMap and Service `created (server dry run)`, then `strict decoding error: unknown field "spec.replica"` |
| Real `helm install` | `.spec.replica: field not declared in schema`, **after** the ConfigMap and Service had been created |

After `replicas:` was restored, the guide's loop printed `dev: ok` and
`prod: ok` (`evidence/stage5-all-environments-ok.txt`). Finally, every chart
file was compared byte-for-byte with the guide's listings, and all twelve
matched.

### 3.7 The release lifecycle (3.2.3)

**Install with `upgrade --install`.** Both environments were installed with
the idempotent CI form, `helm upgrade --install ... --wait`. Dev printed its
NOTES with `curl http://localhost:30080`. Prod, which is a ClusterIP, printed
port-forward instructions instead. Every object carried
`app.kubernetes.io/managed-by: Helm`, `meta.helm.sh/release-name` and
`meta.helm.sh/release-namespace` (`evidence/lifecycle1-install-dev-prod.txt`).

```text
$ helm list -A
webapp-dev    dso202-dev    1   ...   deployed   webapp-0.1.0   1.30-alpine
webapp-prod   dso202-prod   1   ...   deployed   webapp-0.1.0   1.30-alpine
$ curl -s http://localhost:30080
    <p>Development build - not for customers</p>
    <p>Environment: dev</p>
```

**`helm test`.** Both test suites reported `Phase: Succeeded`. The prod test
Pod's log was exactly the line it grepped for, `<p>Environment: prod</p>`
(`evidence/lifecycle2-helm-test.txt`).

**The checksum drives a rollout.** Only `page.message` in
`environments/dev.yaml` was changed. On upgrade, `checksum/config` changed
from `534e2ce7…` to `4297486c…`, a new Pod replaced the old one, and the
page showed the v2 message. `helm rollback webapp-dev 1` brought the
original message back as revision 3. The file was then restored to the
guide's text (`evidence/lifecycle3-upgrade-rollback.txt`).

**`--rollback-on-failure`.** An upgrade to a nonexistent image tag with
`--rollback-on-failure --timeout 60s` failed with `not ready ... Updated:
1/3`, and Helm then rolled back on its own. The history shows revision 2
`failed` followed by revision 3 "Rollback to 1". During the whole failure
the three original Pods stayed `Running`: the rolling update could not
remove any old Pod while the new one never became ready
(`evidence/lifecycle4-rollback-on-failure.txt`).

**Drift under server-side apply.** `kubectl scale --replicas=5` was run on
the prod Deployment, then a plain `helm upgrade` refused to overwrite it:

```text
Error: UPGRADE FAILED: conflict occurred while applying object dso202-prod/webapp-prod apps/v1, Kind=Deployment:
Apply failed with 1 conflict: conflict with "kubectl" with subresource "scale" using apps/v1: .spec.replicas
```

`--force-conflicts` took the field back, and the Deployment returned to
3/3. `managedFields` then showed `helm` (operation `Apply`) owning
`spec.replicas` again. Under Helm 3's client-side apply, the 5 would have
been silently overwritten (`evidence/lifecycle5-drift-ssa.txt`).

**Ownership, NodePorts and selectors.**
(`evidence/lifecycle6-ownership-nodeport-selector.txt`)

- **Ownership refusal.** A ConfigMap `webapp-staging` was created with
  `kubectl`. `helm install webapp-staging` then refused it:
  `exists and cannot be imported into the current release: invalid
  ownership metadata`. The error named each missing label and annotation,
  and the hand-made ConfigMap kept its data.
- **NodePort clash.** A second release using `dev.yaml` in another
  namespace failed with `nodePort: Invalid value: 30080: provided port is
  already allocated`.
- **Renaming creates new objects.** `--set nameOverride=site` changes
  `webapp.fullname` as well, so Helm tried to *create* `webapp-dev-site`
  objects. The new Service hit the NodePort clash, and the upgrade failed,
  but only after it had created a ConfigMap `webapp-dev-site`.
- **Selector change causes a real outage.** With the name pinned
  (`--set fullnameOverride=webapp-dev`), only the selector label changed.
  The Deployment was rejected (`spec.selector: ... field is immutable`),
  but the Service had already been applied with selector
  `app.kubernetes.io/name=site`. That selector matches no Pod: the
  EndpointSlice showed `ENDPOINTS <unset>`, and `curl localhost:30080`
  failed (`HTTP 000`, exit code 56). A release marked `failed` was
  therefore still serving nothing.
- **Recovery.** `helm rollback webapp-dev 3 --wait` restored the selector,
  the endpoint (`10.244.2.9`) and `HTTP 200`. The `webapp-dev-site`
  ConfigMap was not removed by the rollback, even though it carries Helm's
  markers for this release: it is in no deployed revision's manifest
  (`helm get manifest ... | grep -c webapp-dev-site` returned `0`). It was
  deleted by hand.

### 3.8 Cleanup

Both releases were uninstalled (`evidence/cleanup.txt`, final state
before cleanup in `evidence/final-state.txt`). Two things survived
`helm uninstall`:

- the namespaces, as the guide predicts;
- the `webapp-*-test-connection` Pods (`Completed`). Test Pods are hooks,
  not part of the release manifest, and their delete policy
  (`before-hook-creation`) removes them only when the next test runs.

The namespaces and the `dso202-p6` cluster were then deleted. The
pre-existing `dso202` cluster was not touched.

## 4. Analysis

The guide ends each section with "Check Your Understanding" questions.
They are answered here, using this run's evidence where it applies.

### 3.2.1 What Helm is

1. **Why does `kubectl apply -f` orphan a deleted object, and how does a
   release record avoid it?** `kubectl apply -f` only sends what is in the
   files now. It keeps no list of what it applied before, so an object
   removed from the files is never named again and stays in the cluster.
   Helm stores the full rendered manifest of every revision in the release
   Secret. On upgrade it compares the old manifest with the new one and
   deletes what disappeared. On uninstall it deletes everything in the
   record. The limit of this showed up in 3.7: `webapp-dev-site` was
   created by a revision that then *failed*. No later revision listed it,
   so nothing deleted it.
2. **Where can a password supplied in a values file be read?** (a) In the
   release record Secret: `helm get values`, or decoding
   `sh.helm.release.v1.<release>.v<n>` as in Stage 1. Anyone allowed to
   read Secrets in the namespace can do this. (b) In the values file
   itself, wherever it is stored, typically version control. With
   `--set`, also in shell history and CI logs.
3. **Kustomize or Helm?** Kustomize suits environment variants of
   manifests a team writes for itself, as in Practical 5's overlays. Helm
   suits software packaged for other people, or third-party software such
   as podinfo, where one versioned, configurable package and a release
   history are needed.

### 3.2.1 Core concepts

1. **Secret for revision 7 of `payments` in `finance`:**
   `sh.helm.release.v1.payments.v7`, in namespace `finance`.
2. **Why removing Tiller improved security.** Tiller ran inside the
   cluster, usually with cluster-admin rights, and acted for anyone who
   could reach it. That bypassed each user's own RBAC. Helm 3 and 4 act
   with the caller's own kubeconfig credentials, so RBAC applies unchanged.
3. **Same release name in two namespaces.** Release records are Secrets
   in the release's namespace, so a name only needs to be unique within
   one namespace. `helm list -A` lists both.

### Stage 1 (published chart)

1. **`helm upgrade r c --set a=1` after an install that set `b=2`:** `b`
   falls back to the chart default. Giving any value flag starts again from
   the defaults. This happened to `replicaCount` here, which went from 2 to
   1. `--reuse-values`, or safer `--reset-then-reuse-values`, would have
   kept it.
2. **Why rollback to 1 gives revision 4:** history is append-only. A
   rollback writes a new revision that copies revision 1's chart and
   values ("Rollback to 1") and marks the others `superseded`, so the
   record shows what happened, in order.
3. **Why prefer an OCI registry:** one system, with one set of access
   controls, holds both images and charts. Content is addressed by digest
   (`sha256:ff3d…` above), so a reference can be pinned to exact bytes.
   No `repo add` or `repo update` state is needed.

### Chart structure

1. **Default replicas change from 1 to 2 in chart `1.4.2`:** `version` must
   increase; `appVersion` does not. It is a compatible change in default
   behaviour, so `1.5.0`. At minimum it must be a new version such as
   `1.4.3`.
2. **Why `_helpers.tpl` never produces an object:** Helm skips files whose
   names begin with `_` when rendering manifests. They only hold `define`
   blocks for other templates to `include`.
3. **The `-0` in `>=1.30.0-0`:** SemVer ranges exclude pre-release versions
   unless the constraint itself has a pre-release part. `-0` lets
   suffixed builds such as `1.36.0-rc.1` or `v1.31.2-eks-…` satisfy the
   constraint.

### Templates

1. `{{ quote (upper .Values.name) }}` as a pipeline:
   `{{ .Values.name | upper | quote }}`.
2. **Inside `range .Values.hosts`,** dot is the current list element (a
   string), which has no `.Release`. Use `{{ $.Release.Name }}`.
3. **Why `include`, not `template`, for labels:** `include` returns text
   that can be piped into `nindent`. `template` writes straight to the
   output, so piping it passes the context instead, which caused the
   `got common.Values` error in Stage 3.

### Values

1. **`helm install r ./c --set a=1 -f x.yaml` where `x.yaml` sets `a: 2`:**
   `a = 1`. `--set` overrides every `-f` file whatever its position, as
   shown when `--set replicaCount=2` written *before* `-f dev.yaml` still
   won.
2. **How `-f dev.yaml -f prod.yaml` exposes a NodePort in prod:** maps merge
   key by key and `prod.yaml` never sets `service`, so dev's `type:
   NodePort` and `nodePort: 30080` survive. This was rendered in Stage 4.
3. **A value `--set` and YAML read differently:** `1.30`. `--set
   image.tag=1.30` keeps the string `"1.30"`, while YAML `tag: 1.30`
   becomes the number `1.3`, which rendered as `nginx:1.3`.

### Validation

1. **Why `helm lint` passes a chart that cannot render with its
   defaults:** lint reports failed `required` calls as `missing required
   values` warnings, not errors. Even `--strict` exited 0 here.
2. **Restrict `service.port` to 80 or 8080:**
   `"port": { "type": "integer", "enum": [80, 8080] }`.
3. **Why `helm template` misses a misspelt field:** it only renders text
   and checks that the result parses as YAML. It has no Kubernetes schema.
   Only the API server knows `spec.replica` is not a field, which is why
   `kubectl apply --dry-run=server` and a real install caught it.

### Beyond the questions: what "failed" means

The two most important results were both partial applies. Helm sends
objects in kind order (ConfigMap, Service, Deployment) and does not apply
them as a transaction. When a later object is rejected, the earlier ones
have already changed. A "failed" release can therefore be serving nothing
at all, as the selector outage showed. In production the protection is to
run `helm template | kubectl apply --dry-run=server` for every environment
in CI, use `--rollback-on-failure` on upgrades, and never change selector
labels.

## 5. Reflection

My first mistake was copying the chart from the PDF export of the guide.
The PDF had flattened the HTML indentation inside the ConfigMap. Every
render looked correct, and lint and template were both happy. The only sign
was that `checksum/config` came out as `8329551a…` instead of the guide's
`534e2ce7…`, and the guide says a correct chart "must reproduce" that hash.
Because the hash covers the whole rendered ConfigMap, it caught a
whitespace-only difference that no other check would have shown. I fetched
the original HackMD text and diffed my files against its code blocks: only
`configmap.yaml` differed, and correcting it reproduced the hash exactly.
From then on I compared every file byte for byte (all twelve match). I now
see the checksum annotation as a cheap fingerprint of rendered output, not
just a rollout trigger.

My second mistake was designing a test that didn't test what I intended. I
used `--set nameOverride=site` to change a selector label, but
`nameOverride` also feeds `webapp.fullname`. So Helm tried to create
`webapp-dev-site` objects, which failed on the NodePort and left an orphan
ConfigMap behind. Reading the rendered `-s templates/deployment.yaml`
output *before* upgrading would have shown the new object name at once.
Pinning the name with `fullnameOverride` produced the real
immutable-selector failure, and with it the most valuable observation of
the practical: the Service had already been changed, so a "failed" upgrade
caused a real outage until I rolled back.

A small Helm 4 difference also tripped me up: `helm list -a` no longer
exists, because Helm 4 lists every status by default.

**Two things remain unclear to me.**

- Right after the failed selector upgrade, the first `curl` still returned
  `HTTP 200`, and only a later request failed. My guess is propagation
  delay: the EndpointSlice and kube-proxy rules had not yet caught up with
  the new selector. I have not confirmed this.
- I am not certain why `helm rollback` did not remove the `webapp-dev-site`
  ConfigMap even though it carries this release's ownership markers. I
  believe rollback deletes only objects listed in the release it is
  replacing (the failed revision 5, which did not include it), but I
  have not checked this against the Helm source.

## 6. References

- DSO202 Unit III 3.2 — Helm (lab guide): https://hackmd.io/RwJPCvlnR727QEgZI_zQYg (accessed 2026-11-03)
- Helm documentation — installing Helm: https://helm.sh/docs/intro/install/ (accessed 2026-11-03)
- Helm releases (v4.3.1): https://github.com/helm/helm/releases (accessed 2026-11-03)
- Helm documentation — chart template guide: https://helm.sh/docs/chart_template_guide/ (accessed 2026-11-03)
- Helm documentation — charts, `Chart.yaml` and values schema: https://helm.sh/docs/topics/charts/ (accessed 2026-11-03)
- Kubernetes — server-side apply and field management: https://kubernetes.io/docs/reference/using-api/server-side-apply/ (accessed 2026-11-03)
- Kubernetes — recommended labels: https://kubernetes.io/docs/concepts/overview/working-with-objects/common-labels/ (accessed 2026-11-03)
- podinfo chart: https://github.com/stefanprodan/podinfo (accessed 2026-11-03)
