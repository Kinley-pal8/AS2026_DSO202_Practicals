# DSO202 Practical 5 Report

**Student:** Kinley Palden
**Date:** 23/10/2026

## 1. Objective

The purpose of this practical was to manage one application across several
environments with Kustomize, without copying its manifests. A single base
(a Deployment, a Service and a generated ConfigMap holding the web page)
was rendered and then specialised by overlays for dev, staging and prod.
The overlays differ in namespace, environment label, replica count, image
tag, page content and, for prod, resource requests and limits. Each
environment was deployed with the safe workflow **render → diff → apply →
verify**. The ConfigMap hash suffix was then observed driving a rollout
when only the page content changed. A new `qa` overlay was written from
scratch using a JSON 6902 patch. For the challenge, a `sandbox` overlay
with `namePrefix` tested whether Kustomize rewrites every reference to a
renamed object.

## 2. Environment

| Field | Value |
| --- | --- |
| Operating system | Kali GNU/Linux Rolling (kernel 7.1.5) |
| Docker version | 29.9.1 |
| kind version | v0.32.0 |
| kubectl version | v1.36.3 (client) |
| Kustomize version | v5.8.1 (built into kubectl) |
| Cluster Kubernetes version | v1.36.1 (cluster `dso202-p5`, 3 nodes) |
| Images | `nginx:1.30-alpine`, `nginx:1.31-alpine` |

```text
$ docker info --format '{{.ServerVersion}}'
29.9.1
$ kind version
kind v0.32.0 go1.26.3 linux/amd64
$ kubectl version --client
Client Version: v1.36.3
Kustomize Version: v5.8.1
```

(`evidence/stage0-versions.txt`)

## 3. Procedure and Observations

### 3.1 Step 1: Check the cluster

A dedicated three-node cluster was created from `cluster/kind-cluster.yaml`
(`evidence/stage1-cluster-create.txt`). The default kubeconfig on this
machine points at a different cluster, so the whole practical ran with a
separate kubeconfig holding only `kind-dso202-p5`. The nginx images were
imported into each node's containerd first, to avoid the Docker Hub IPv6
fault recorded in Practicals 1 and 2.

```text
$ kubectl config current-context
kind-dso202-p5
$ kubectl get nodes -o wide
NAME            STATUS   ROLES           AGE   VERSION   INTERNAL-IP ...
control-plane   Ready    control-plane   27s   v1.36.1   172.18.0.4
worker-node-1   Ready    <none>          16s   v1.36.1   172.18.0.3
worker-node-2   Ready    <none>          16s   v1.36.1   172.18.0.5
```

All three nodes were `Ready`, and `kubectl version --client -o yaml`
reported `kustomizeVersion: v5.8.1`. This confirms that `kubectl -k` and
`kubectl kustomize` are available without a separate binary.
(`evidence/stage1-cluster-check.txt`)

### 3.2 Step 2: Repository tree

The `examples/webapp` tree was not supplied with the guide, so it was
written for this practical, following the expected structure:

```text
$ tree examples/webapp          # final state, including qa and sandbox
examples/webapp
├── base
│   ├── deployment.yaml
│   ├── index.html
│   ├── kustomization.yaml
│   └── service.yaml
└── overlays
    ├── dev
    │   ├── index.html
    │   ├── kustomization.yaml
    │   └── namespace.yaml
    ├── prod
    │   ├── index.html
    │   ├── kustomization.yaml
    │   ├── namespace.yaml
    │   └── patch-resources.yaml
    ├── qa
    │   ├── index.html
    │   ├── kustomization.yaml
    │   ├── namespace.yaml
    │   └── patch-annotation.yaml
    └── sandbox
        ├── index.html
        ├── kustomization.yaml
        └── namespace.yaml
```

(`evidence/stage2-tree.txt` holds the tree before qa and sandbox were added.)

- **Files that exist only once for all environments:**
  `base/deployment.yaml` and `base/service.yaml`, plus the base generator
  declaration in `base/kustomization.yaml`.
- **Values that differ between environments:** namespace, the
  `environment` label, the `training.example.com/stage` annotation, the
  replica count, the nginx image tag, the page content and, for prod only,
  container resources.
- **Where those differences live:** each overlay's `kustomization.yaml`
  (via `namespace`, `labels`, `commonAnnotations`, `replicas`, `images`
  and `configMapGenerator` with `behavior: replace`), plus one patch file
  where a plain field is not enough (`prod/patch-resources.yaml`,
  `qa/patch-annotation.yaml`).

### 3.3 Step 3: Render the base

`kubectl kustomize examples/webapp/base` produced three objects:

```text
$ kubectl kustomize examples/webapp/base | grep '^kind:'
kind: ConfigMap
kind: Service
kind: Deployment

$ kubectl kustomize examples/webapp/base | grep 'name: web-content'
  name: web-content-c6fgg9gb49
          name: web-content-c6fgg9gb49
```

The first match is the generated ConfigMap's own name. The second is the
Deployment's volume reference. Kustomize rewrote it from the logical name
`web-content` in `base/deployment.yaml` to the hashed name.
(`evidence/stage3-render-base.txt`)

**Why the name is not exactly `web-content`:** `configMapGenerator` appends
a suffix computed from the ConfigMap's content. The name therefore
identifies one exact version of the data. Changing `index.html` produces a
different name, so a different object. Any workload that refers to it gets
a changed pod template, which forces Kubernetes to roll out new pods.
Without the suffix, editing a ConfigMap in place would leave running pods
on stale content.

### 3.4 Step 4: Compare overlays

The dev and prod renders were saved to `evidence/rendered/` and compared
(full diff: `evidence/stage4-diff-dev-prod.txt`). Excerpt:

```diff
-  name: webapp-dev
+  name: webapp-prod
...
-  name: web-content-hchfg967gd
-  namespace: webapp-dev
+  name: web-content-bg6bk47k7d
+  namespace: webapp-prod
...
-  replicas: 1
+  replicas: 3
...
-      - image: nginx:1.30-alpine
+      - image: nginx:1.31-alpine
...
           limits:
+            cpu: 250m
+            memory: 128Mi
+          requests:
             cpu: 100m
             memory: 64Mi
-          requests:
-            cpu: 50m
-            memory: 32Mi
```

Seven environment differences were identified:

| # | Category | dev | prod | Source in overlay |
| --- | --- | --- | --- | --- |
| 1 | Namespace | `webapp-dev` | `webapp-prod` | `namespace:` + `namespace.yaml` |
| 2 | Environment label | `environment: dev` | `environment: prod` | `labels:` |
| 3 | Replicas | 1 | 3 | `replicas:` |
| 4 | Image tag | `nginx:1.30-alpine` | `nginx:1.31-alpine` | `images:` |
| 5 | Resources | 50m/32Mi → 100m/64Mi | 100m/64Mi → 250m/128Mi | `patch-resources.yaml` (prod only) |
| 6 | Web content / ConfigMap hash | `DEV environment`, `-hchfg967gd` | `PROD environment`, `-bg6bk47k7d` | `configMapGenerator` `behavior: replace` |
| 7 | Annotation | `stage: development` | `stage: production` | `commonAnnotations:` |

In the diff, the `limits:`/`requests:` hunk looks like a reordering, but it
is a value change. Lines line up differently because prod's limits equal
dev's requests. Reading the two rendered blocks side by side (Step 9)
confirms this.

### 3.5 Step 5: Deploy dev (render → diff → apply → verify)

**Render.** The full render, of which the following is an excerpt, was
inspected before anything touched the cluster
(`evidence/stage5-dev-render.txt`):

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  annotations:
    training.example.com/stage: development
  labels:
    app.kubernetes.io/name: webapp
    app.kubernetes.io/part-of: dso202-practical-05
    environment: dev
  name: webapp
  namespace: webapp-dev
spec:
  replicas: 1
  ...
      containers:
      - image: nginx:1.30-alpine
  ...
      volumes:
      - configMap:
          name: web-content-hchfg967gd
        name: content
```

**Diff.** The first diff failed:

```text
$ kubectl diff -k examples/webapp/overlays/dev || true
Error from server (NotFound): namespaces "webapp-dev" not found
```

`kubectl diff` performs a server-side dry-run of every object. A dry-run of
a namespaced object into a namespace that does not exist yet is rejected,
even though the same batch also creates that Namespace. The same thing
happened for staging, prod and qa on their first diff. After apply, the
same command works. A later re-run against dev showed no output and
`exit code: 0`, meaning live state matched the render
(`evidence/stage5-dev-diff.txt`).

**Apply and verify** (`evidence/stage5-dev-apply.txt`,
`evidence/stage5-dev-get-all.txt`):

```text
$ kubectl apply -k examples/webapp/overlays/dev
namespace/webapp-dev created
configmap/web-content-hchfg967gd created
service/webapp created
deployment.apps/webapp created

$ kubectl get all -n webapp-dev
NAME                         READY   STATUS    RESTARTS   AGE
pod/webapp-76478f765-kwbns   1/1     Running   0          6s

NAME             TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)   AGE
service/webapp   ClusterIP   10.96.149.205   <none>        80/TCP    6s

NAME                     READY   UP-TO-DATE   AVAILABLE   AGE
deployment.apps/webapp   1/1     1            1           6s

NAME                               DESIRED   CURRENT   READY   AGE
replicaset.apps/webapp-76478f765   1         1         1       6s
```

The Deployment kept the base name `webapp`. Only the namespace separates
it from the same-named Deployments in the other environments.

### 3.6 Step 6: Test the application

The guide's `port-forward ... 8080:80` produced a confusing result: `curl
http://127.0.0.1:8080` returned an nginx **404**, while the pod's
readiness probe on `/` was passing. Running `wget` inside the pod returned
the correct DEV page, so the problem was on the host side:

```text
$ docker ps --format '{{.Names}} {{.Ports}}' | grep 8080
dso202-control-plane 0.0.0.0:30080->30080/tcp, 0.0.0.0:8080->80/tcp, ...
```

The Practical 1 cluster publishes host port 8080 for its ingress. The
port-forward could not bind, and curl reached that cluster's ingress
nginx instead. Using local port 18080 fixed it:

```text
$ kubectl port-forward -n webapp-dev service/webapp 18080:80
Forwarding from 127.0.0.1:18080 -> 80
$ curl -s http://127.0.0.1:18080
    <h1>DEV environment</h1>
    <p>Served from namespace webapp-dev by the webapp overlay "dev".</p>
```

The response identifies the development environment. The port-forward was
then stopped. (`evidence/stage6-dev-curl.txt`)

### 3.7 Step 7: ConfigMap hash behaviour

Only `overlays/dev/index.html` was edited, changing the heading to
`<h1>DEV v2 — configuration changed</h1>`. Full record:
`evidence/stage7-hash-rollout.txt`.

| | Before | After |
| --- | --- | --- |
| Rendered ConfigMap name | `web-content-hchfg967gd` | `web-content-kg9fgb575f` |
| Deployment volume reference | `web-content-hchfg967gd` | `web-content-kg9fgb575f` |
| ReplicaSet | `webapp-76478f765` | `webapp-6b6b5699b5` (old one scaled to 0) |
| Pod | `webapp-76478f765-kwbns` | `webapp-6b6b5699b5-279x5` |
| Rollout revision | 1 | 2 |
| Served heading | `DEV environment` | `DEV v2 — configuration changed` |

The re-render showed the new name **before** anything was applied. The
diff then showed exactly two kinds of change: one new ConfigMap object, and
a single changed line in the Deployment.

```text
-          name: web-content-hchfg967gd
+          name: web-content-kg9fgb575f
```

```text
$ kubectl apply -k examples/webapp/overlays/dev
namespace/webapp-dev unchanged
configmap/web-content-kg9fgb575f created
service/webapp unchanged
deployment.apps/webapp configured

$ kubectl get pods -n webapp-dev -o wide
NAME                      READY   STATUS        RESTARTS   AGE
webapp-6b6b5699b5-279x5   1/1     Running       0          2s
webapp-76478f765-kwbns    1/1     Terminating   0          54s
```

**The chain:**

```text
file content changed          overlays/dev/index.html: new <h1>
→ generated ConfigMap content changed      data.index.html differs
→ generated ConfigMap name hash changed    -hchfg967gd → -kg9fgb575f
→ Deployment reference changed             volumes[0].configMap.name rewritten by Kustomize
→ Deployment pod template changed          .spec.template is now different
→ rollout occurred                         new ReplicaSet 6b6b5699b5, revision 2, pod replaced
```

Kubernetes itself never noticed that "the page changed". The Deployment
controller only reacts to changes in `.spec.template`. The hash suffix
turns a content change into a name change, and Kustomize's reference
rewriting carries that name change into the pod template. That is what
makes the rollout happen.

One side effect: `kubectl apply` does not delete the previous ConfigMap.
After the rollout both `web-content-hchfg967gd` and `web-content-kg9fgb575f`
existed (`evidence/final-state.txt`). At cleanup, `kubectl delete -k`
removed only the current one, because the old one is no longer in the
render. The orphan disappeared only because its namespace was deleted. The
old ConfigMap is what a `kubectl rollout undo` would need, but in long-lived
environments these orphans pile up unless something prunes them.

### 3.8 Step 8: Deploy staging and prod

Both followed the same diff → apply sequence. Their first diffs failed on
the missing namespace exactly as dev's did
(`evidence/stage8-staging-prod.txt`).

```text
$ kubectl get deploy -A -l app.kubernetes.io/name=webapp \
    -o custom-columns=NAMESPACE:...,ENV:...,REPLICAS:...,IMAGE:...
NAMESPACE        ENV       REPLICAS   IMAGE
webapp-dev       dev       1          nginx:1.30-alpine
webapp-prod      prod      3          nginx:1.31-alpine
webapp-staging   staging   2          nginx:1.31-alpine

$ kubectl get pods -A -l app.kubernetes.io/name=webapp -o wide
NAMESPACE        NAME                      READY   STATUS    NODE
webapp-dev       webapp-6b6b5699b5-279x5   1/1     Running   worker-node-2
webapp-prod      webapp-9c4d868d8-5swzg    1/1     Running   worker-node-2
webapp-prod      webapp-9c4d868d8-9gzb8    1/1     Running   worker-node-1
webapp-prod      webapp-9c4d868d8-mdqrw    1/1     Running   worker-node-2
webapp-staging   webapp-b5448c4bf-klfs6    1/1     Running   worker-node-1
webapp-staging   webapp-b5448c4bf-t7qbx    1/1     Running   worker-node-2
```

**Replica counts by environment:** dev 1, staging 2, prod 3. The
`-l app.kubernetes.io/name=webapp` selector found every environment
because that label comes from the shared base.

### 3.9 Step 9: The production patch

`overlays/prod/patch-resources.yaml` names only the container (`name:
nginx`) and the four resource values. The rendered prod Deployment
(`evidence/stage9-prod-patch.txt`) still contains everything else from the
base, including the port, readiness probe and volume mount:

```yaml
      containers:
      - image: nginx:1.31-alpine
        name: nginx
        ports:
        - containerPort: 80
          name: http
        readinessProbe: ...          # from base, untouched
        resources:
          limits:
            cpu: 250m                # from patch
            memory: 128Mi
          requests:
            cpu: 100m
            memory: 64Mi
        volumeMounts: ...            # from base, untouched
```

```text
prod: {"limits":{"cpu":"250m","memory":"128Mi"},"requests":{"cpu":"100m","memory":"64Mi"}}
dev:  {"limits":{"cpu":"100m","memory":"64Mi"},"requests":{"cpu":"50m","memory":"32Mi"}}
```

- **Were the base resource values deleted entirely or merged?** Merged.
  The strategic merge patch matched the container by its merge key
  (`name: nginx`) and overrode only the keys it supplied. Because it
  supplied all four resource values, all four changed. Every sibling field
  of the container was kept, and the list of containers was not replaced.
  If the patch had given only `limits.memory`, the other three values
  would have stayed at the base values.
- **Which environment owns the production-specific resource policy?** The
  `prod` overlay, and only the prod overlay. The base and every other
  overlay are unaffected, as the dev values above show.
- **Why is a patch better than copying `deployment.yaml` into `prod/`?** A
  copy would duplicate about 40 lines to change 4. It would silently stop
  receiving base changes, such as a new probe or a security fix, and a
  reviewer would have to diff the copy against the base to find what is
  actually prod-specific. The patch is the prod-specific policy and nothing
  else, and everything else keeps flowing from the base.

### 3.10 Step 10: QA overlay with a JSON 6902 patch

The QA overlay (`overlays/qa/`) uses the same base and copies neither base
file. Its files:

`kustomization.yaml`

```yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

namespace: webapp-qa

resources:
  - ../../base
  - namespace.yaml

labels:
  - pairs:
      environment: qa
    includeSelectors: false
    includeTemplates: true

replicas:
  - name: webapp
    count: 2

configMapGenerator:
  - name: web-content
    behavior: replace
    files:
      - index.html

# JSON 6902 patch: explicit operations against an explicit target.
patches:
  - path: patch-annotation.yaml
    target:
      group: apps
      version: v1
      kind: Deployment
      name: webapp
```

`patch-annotation.yaml`

```yaml
- op: add
  path: /metadata/annotations/training.example.com~1owner
  value: qa-team
```

`namespace.yaml` declares `webapp-qa`. `index.html` holds a unique "QA
environment" page.

The first version of the patch used the path
`/metadata/annotations/training.example.com/owner`, and the render refused
it (Section 5 explains why). The corrected render showed the annotation on
the Deployment, and only on the Deployment
(`evidence/stage10-qa.txt`):

```text
$ kubectl kustomize examples/webapp/overlays/qa | grep -n 'training.example.com/owner'
52:    training.example.com/owner: qa-team
```

After diff and apply, the live object carried it:

```text
$ kubectl get deployment webapp -n webapp-qa -o yaml
metadata:
  annotations:
    deployment.kubernetes.io/revision: "1"
    kubectl.kubernetes.io/last-applied-configuration: ...
    training.example.com/owner: qa-team
  labels:
    ...
    environment: qa
  name: webapp
  namespace: webapp-qa
spec:
  replicas: 2
```

Both QA pods were Running and served `<h1>QA environment</h1>`.

### 3.11 Step 11: Cleanup

Every overlay was deleted with `kubectl delete -k`, including qa and
sandbox. No `webapp-` namespace remained (`evidence/stage11-cleanup.txt`):

```text
$ kubectl get ns | grep 'webapp-' || true
$ kubectl get ns
NAME                 STATUS   AGE
default              Active   3m58s
kube-node-lease      Active   3m58s
kube-public          Active   3m58s
kube-system          Active   3m58s
local-path-storage   Active   3m53s
```

The `dso202-p5` kind cluster was then deleted. The Practical 1 cluster was
left untouched.

### 3.12 Challenge: `namePrefix` in a `sandbox` overlay

A `sandbox` overlay adds `namePrefix: sandbox-` and nothing else
structural. Before rendering it, a prediction of every name and reference
was written down (`evidence/challenge-sandbox-prediction.md`). It was then
compared with the render and with the live objects
(`evidence/challenge-sandbox.txt`):

| Field | Predicted | Observed | Match |
| --- | --- | --- | --- |
| Deployment name | `sandbox-webapp` | `sandbox-webapp` | yes |
| Service name | `sandbox-webapp` | `sandbox-webapp` | yes |
| ConfigMap name | `sandbox-web-content-<hash>` | `sandbox-web-content-8ddgb58854` | yes |
| Deployment → ConfigMap volume reference | rewritten to match | `sandbox-web-content-8ddgb58854` | yes |
| Namespace name | unsure; guessed unchanged | `webapp-sandbox` (not prefixed) | yes |
| Labels, Deployment selector, Service selector | unchanged | unchanged | yes |
| Container / volume / port names | unchanged | `nginx` / `content` / `http` | yes |
| ReplicaSet / Pod | `sandbox-webapp-…` | `sandbox-webapp-7fb5f85cfc-62q9w` | yes |
| EndpointSlice | not predicted | `sandbox-webapp-n9jv8` | (extra) |

The important line is the volume reference. Renaming the ConfigMap alone
would have left the pod stuck in `ContainerCreating`, waiting for a
ConfigMap called `web-content-…` that does not exist. Kustomize knows that
`spec.template.spec.volumes[].configMap.name` is a reference to a
ConfigMap, and renamed it together with its target. Labels and selectors
were not touched, and they did not need to be: the Service finds pods by
label, not by name. The functional proof was `wget http://sandbox-webapp/`
from inside the pod, which returned the SANDBOX page through the renamed
Service. The Namespace was the one uncertain prediction. Kustomize leaves
Namespace names alone, which is necessary because the `namespace:` field
and every object's `metadata.namespace` must still point at it.

## 4. Analysis

**1. Strategic merge patch vs JSON 6902 patch**

| | Strategic merge patch (prod) | JSON 6902 patch (qa) |
| --- | --- | --- |
| Shape | A partial Kubernetes object that looks like the resource | A list of operations: `op`, `path`, `value` |
| How it finds the target | `apiVersion`/`kind`/`metadata.name` inside the patch | An explicit `target:` selector in `kustomization.yaml` |
| How lists are handled | Merged by schema-defined merge keys (containers by `name`), so one container can be changed without restating the others | Addressed by position (`/spec/template/spec/containers/0/...`), so reordering the list silently retargets the patch |
| Operations available | Add/replace by merging; deletion needs special `$patch: delete` directives | `add`, `remove`, `replace`, `move`, `copy`, `test`, all explicit |
| Failure mode | Lenient: a misspelt field is often just merged in as a new field | Strict: a path that does not resolve aborts the render with an error |
| Best for | Changing several fields of a known object in the same shape a reader already knows (resources, env vars, probes) | Small, surgical, exact edits, especially to map keys or list positions, or when an explicit `remove` is needed |

The QA annotation suits JSON 6902 because it is one exact key. The prod
resources suit strategic merge because they are a block of fields inside a
list item that is best identified by name.

**2. Why the Deployment selector was not given the `environment` label.**
The overlays use `includeSelectors: false` with `includeTemplates: true` for
`environment`. Pods still carry the label, but `spec.selector` does not.
A Deployment's selector is immutable after creation. If an environment
label were later added to the selector, `kubectl apply` would fail on every
existing Deployment. The base's own labels do go into the selectors, but
they are set once and never change.

**3. What `kubectl diff` revealed that `apply` would have hidden.** In Step
7 the diff showed, before any change, that the content edit would create
one new object and change exactly one line in the Deployment. That
predicts a rollout. Applied blind, the same edit would have looked like
"only a text change" until pods started restarting.

## 5. Reflection

The Kustomize mistake I made was in the QA JSON 6902 patch. I wrote the
annotation path the way the key reads:

```yaml
- op: add
  path: /metadata/annotations/training.example.com/owner
  value: qa-team
```

The render failed immediately, before anything reached the cluster:

```text
error: add operation does not apply: doc is missing path:
"/metadata/annotations/training.example.com/owner": missing value
```

The error message itself gave it away. It reports the *whole* path as
missing, which only makes sense if the `/` inside the key is being read as
a path separator. In other words, the patch was asking for a map called
`training.example.com` containing a key `owner`. In a JSON Pointer (RFC
6901), a literal `/` inside a key must be written as `~1` (and `~` as
`~0`). After changing the path to `.../training.example.com~1owner`, the
render showed `training.example.com/owner: qa-team` on the Deployment, and
on no other object (`evidence/stage10-qa-attempts.txt`). This is why the
guide says not to proceed until the annotation appears in the rendered
output. Without rendering first, the same mistake would surface as a
failed `kubectl apply` in the middle of a deploy, instead of a clean error
on my own machine.

The second obstacle was outside Kustomize: the Step 6 port-forward on 8080
returned a 404 from a *different* nginx. That page looked plausible enough
that I nearly started debugging the `index.html` ConfigMap. Checking from
inside the pod first (`kubectl exec ... wget`) proved that the workload was
fine, which moved the search to the host. There, `docker ps` showed the
Practical 1 cluster holding port 8080. The lesson I'm keeping is to verify
from the inside out before blaming a manifest.

If I repeated this practical, I would choose a less common local port from
the start, and I would add a pruning step for old generated ConfigMaps
(Section 3.7) in any long-lived environment.

One thing remains unclear to me. RFC 6902 says `add` requires the parent
of the target location to exist, but the QA base Deployment has no
`metadata.annotations` map, and the corrected patch still worked. My guess
is that Kustomize adds its own internal bookkeeping annotations to each
resource while building, so the map exists while patches run, and those
annotations are stripped before output. I have not confirmed this in the
Kustomize source. Until I have, I would not rely on the same patch working
in another JSON-patch tool.

## 6. References

- Kustomize reference — kustomization fields (`labels`, `images`, `replicas`, `configMapGenerator`, `namePrefix`, `patches`): https://kubectl.docs.kubernetes.io/references/kustomize/kustomization/ (accessed 2026-10-23)
- Kubernetes: Declarative management of objects using Kustomize: https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/ (accessed 2026-10-23)
- RFC 6902 — JSON Patch: https://www.rfc-editor.org/rfc/rfc6902 (accessed 2026-10-23)
- RFC 6901 — JSON Pointer (escaping `/` as `~1`): https://www.rfc-editor.org/rfc/rfc6901 (accessed 2026-10-23)
- Kubernetes: Update API objects in place using kubectl patch (strategic merge patch semantics): https://kubernetes.io/docs/tasks/manage-kubernetes-objects/update-api-object-kubectl-patch/ (accessed 2026-10-23)
- Lab guide source: https://hackmd.io/@sarojsanyasi/BJ6jbmdFze
