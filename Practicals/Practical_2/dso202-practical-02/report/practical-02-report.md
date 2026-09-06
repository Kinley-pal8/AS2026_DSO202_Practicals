# DSO202 Practical 2 Report

**Student:** Kinley Palden
**Date:** 07/09/2026

## 1. Objective

The purpose of this practical was to implement persistent storage for a
stateful application in Kubernetes and to understand the controller built
specifically for stateful workloads, the StatefulSet. Building on the
disposable Pods of Practical 1, this practical worked through the full
storage stack in order: static provisioning of a PersistentVolume by hand,
dynamic provisioning through a StorageClass and its `WaitForFirstConsumer`
binding mode, a deliberate anti-pattern (a three-replica Deployment sharing
one PersistentVolumeClaim) built to demonstrate exactly why a Deployment
cannot own state, and finally two StatefulSets — a small "webnote" service
used to exercise scaling, ordered rollout, and stable per-Pod identity, and a
real PostgreSQL 18 database used to prove that rows survive the deletion and
replacement of the Pod that wrote them.

This practical covers descriptor sections Unit I 1.2.5, 1.4.1, 1.4.2, 1.4.3,
1.5.3 and Unit II 2.1.1–2.1.4, and addresses learning outcome LO4
(persistent storage, Stages 2, 3, 5, 6, 7) primarily, with LO2 (multiple
resource types, Stages 4–7), LO3 (kubectl for troubleshooting, used
throughout) and LO1 (locating the storage provisioner as a cluster add-on,
Stage 1) reinforced.

## 2. Environment

| Field | Value |
| --- | --- |
| Operating system | Kali GNU/Linux Rolling |
| Docker version | 29.7.2 |
| kind version | v0.32.0 |
| kubectl version | v1.36.3 (client) |
| Cluster Kubernetes version | v1.36.1 |
| PostgreSQL image tag | `postgres:18-alpine`, resolved at runtime to PostgreSQL 18.6 |

```text
$ docker info --format '{{.ServerVersion}}'
29.7.2
$ kind version
kind v0.32.0 go1.26.3 linux/amd64
$ kubectl version --client
Client Version: v1.36.3
```

(`evidence/stage0-versions.txt`)

## 3. Procedure and Observations

### 3.1 Stage 0: Prerequisites

The Practical 1 cluster was already absent (`kind get clusters` reported
none), so no deletion step was needed. The host directory used by the static
PV was created before the cluster, as the guide requires, since kind mounts
it into a node at cluster-creation time.

```text
$ mkdir -p /tmp/dso202-p2-storage && ls -ld /tmp/dso202-p2-storage
drwxrwxr-x 2 kp kp 40 Sep  7 22:05 /tmp/dso202-p2-storage
```

(`evidence/stage0-prereqs.txt`)

### 3.2 Stage 1: Cluster, namespace, and the storage landscape

The cluster (`dso202-p2`) was created with three nodes and the host
directory bound into `worker-node-1` at `/mnt/dso202-static`, confirmed
directly on the node:

```text
$ docker exec dso202-p2-worker ls -ld /mnt/dso202-static
drwxrwxr-x 2 1000 1000 40 Sep  7 16:05 /mnt/dso202-static
```

(`evidence/stage1-static-mount.txt`)

The namespace, quota/limits, and the retaining StorageClass were applied,
and the quota's storage-specific caps were confirmed:

```text
$ kubectl describe resourcequota dso202-p2-quota
dso202-retain.storageclass.storage.k8s.io/persistentvolumeclaims  0     4
persistentvolumeclaims                                            0     12
requests.storage                                                  0     20Gi
standard.storageclass.storage.k8s.io/requests.storage             0     12Gi
```

Both StorageClasses were listed, confirming the same provisioner
(`rancher.io/local-path`) backs both, differing only in `RECLAIMPOLICY`:

```text
$ kubectl get storageclass
NAME                 PROVISIONER             RECLAIMPOLICY   VOLUMEBINDINGMODE      ALLOWVOLUMEEXPANSION
dso202-retain        rancher.io/local-path   Retain          WaitForFirstConsumer   false
standard (default)   rancher.io/local-path   Delete          WaitForFirstConsumer   false
```

The provisioner Pod was located in its own namespace, `local-path-storage`,
and its target write path (`/var/local-path-provisioner`) was read directly
from its ConfigMap rather than assumed.

(`evidence/stage1-nodes.txt`, `evidence/stage1-quota-storageclass-provisioner.txt`)

### 3.3 Stage 2: Static provisioning and the meaning of Retain

The static PV bound to the claim immediately, with no provisioner involved,
because `manual` names no real StorageClass object:

```text
$ kubectl get storageclass manual
Error from server (NotFound): storageclasses.storage.k8s.io "manual" not found
```

The writer Pod landed on `worker-node-1` although no `nodeSelector` was
written into its manifest — the volume's `nodeAffinity` dictated placement.
The ledger file grew across two Pod recreations (`evidence/stage2-ledger-two-lines.txt`).
Deleting the claim moved the PV to `Released`, not `Available`:

```text
$ kubectl get pv
NAME            STATUS     CLAIM                                STORAGECLASS
pv-web-static   Released   dso202-practical-02/pvc-web-static    manual
```

Deleting the PV object itself removed only the API entry; the ledger file on
the host was untouched (`evidence/stage2-pv-deleted-data-intact.txt`).
Recreating all three objects produced a third ledger line, on top of the
two written before any of the three current objects existed:

```text
$ kubectl exec static-writer -- cat /data/ledger.txt
2026-09-07T16:06:15Z start pod=static-writer node=worker-node-1
2026-09-07T16:06:58Z start pod=static-writer node=worker-node-1
2026-09-07T16:07:46Z start pod=static-writer node=worker-node-1
```

(`evidence/stage2-*.txt`)

### 3.4 Stage 3: Dynamic provisioning, and two uncomfortable truths

The dynamic claim stayed `Pending` immediately after creation, with the
event explaining exactly why:

```text
Normal  WaitForFirstConsumer  ...  waiting for first consumer to be created before binding
```

Applying a consuming Pod bound it at once, auto-generating a PV named
`pvc-<UID>` with `RECLAIMPOLICY: Delete`. Both uncomfortable truths were
reproduced exactly as described:

```text
$ kubectl exec dynamic-writer -- df -h /data
Filesystem      Size  Used Available Use%  Mounted on
/dev/nvme0n1p8  186.5G 23.7G  153.3G  13%  /data
```

A 1Gi claim, and the container sees the whole node filesystem — nothing
prevents it from filling the disk.

```text
$ kubectl patch pvc dynamic-data --type merge -p '{"spec":{"resources":{"requests":{"storage":"2Gi"}}}}'
Error from server (Forbidden): persistentvolumeclaims "dynamic-data" is forbidden: only dynamically provisioned pvc can be resized and the storageclass that provisions the pvc must support resize
```

Deleting the claim removed the PV and the node directory, confirming the
`Delete` policy — with one real-world nuance not shown in the guide's
example output: the PV was not gone the instant the claim was deleted. It
passed through a brief `Released` phase (the node directory still present)
before the provisioner's asynchronous cleanup actually removed both, roughly
five to ten seconds later. This is recorded in full in
`evidence/stage3-delete-policy-confirmed.txt`, where the first `kubectl get
pv` still shows the volume `Released` and the second, taken after a short
wait, shows it gone.

(`evidence/stage3-*.txt`)

### 3.5 Stage 4: Why a Deployment cannot own state

All three observations were reproduced as the guide predicts:

**Observation 1.** All three `shared-writer` replicas were scheduled onto
`worker-node-1`, although the Deployment expresses no node preference — the
single RWO claim, bound to a volume on one node, removed the scheduler's
freedom.

**Observation 2.** All three replicas wrote into the same `visitors.log`:

```text
$ kubectl exec deploy/shared-writer -- cat /data/visitors.log
2026-09-07T16:09:15Z pod=shared-writer-7fd8f666d5-n99qw node=worker-node-1
2026-09-07T16:09:15Z pod=shared-writer-7fd8f666d5-tnrsx node=worker-node-1
2026-09-07T16:09:16Z pod=shared-writer-7fd8f666d5-jddd9 node=worker-node-1
```

**Observation 3.** Deleting all three replicas produced three entirely new
names, with no way to refer to "the first replica" across the restart.

One extra, genuinely encountered detail belongs here: the writer containers
run `sh -c '... ; sleep infinity'`. Because the shell (not `sleep`) is PID 1
and does not forward `SIGTERM` to its child, the deleted Pods sat in
`Terminating` for the full default 30-second grace period before being
force-killed, rather than exiting immediately. The first `kubectl get pods`
taken 15 seconds after deletion (as the guide's own timing suggests) showed
six Pods — three new, three still `Terminating` — not three. Waiting the
full grace period out produced the clean three-Pod result the guide shows.
This is captured directly in `evidence/stage4-observation3-no-identity.txt`.

(`evidence/stage4-*.txt`)

### 3.6 Stage 5: StatefulSets and stable identity

The headless Service was created first (`CLUSTER-IP: None`), then the
`webnote` StatefulSet. Pod creation stalled part-way through — `webnote-0`
came up, but `webnote-1` sat in `ImagePullBackOff` for its `nginx` container,
with the event log showing:

```text
Failed to pull image "nginx:1.30-alpine": ... dial tcp: lookup auth.docker.io on 172.18.0.1:53: server misbehaving
Failed to pull image "nginx:1.30-alpine": ... dial tcp [2600:9000:...]:443: connect: network is unreachable
```

This is the identical class of fault recorded in the Practical 1 report: the
node containers' route to some Docker Hub CDN endpoints over IPv6 is
unusable on this host, even though the host itself resolves and pulls the
same image over IPv4 without issue. It was fixed the same way Practical 1's
report describes, generalised to every remaining image the practical needed:
`docker pull` on the host for `nginx:1.30-alpine`, `nginx:1.31-alpine`,
`busybox:1.37` and `postgres:18-alpine`, then `docker save <image> | docker
exec -i <node-container> ctr --namespace=k8s.io images import -` into all
three node containers directly. (`kind load docker-image`, the tool's own
documented mechanism, failed with `ctr: content digest ... not found`,
because this Docker installation uses the containerd image-store backend,
which keeps a multi-platform manifest list on disk while holding only the
current platform's actual layer content — `kind load`'s `--all-platforms`
import then fails looking for blobs that were never pulled. Importing a
single-platform `docker save` tarball directly sidesteps this.) After the
import, all three `webnote` Pods, and later the PostgreSQL Pod, pulled
instantly from the node's local cache.

With the images cached, StatefulSet Pod creation was confirmed ordered
(each ordinal reaches `Running`/`Ready` before the next is created — visible
in the event timestamps in `evidence/final-state-events.txt`), and three
separate, individually labelled claims were generated from the one
`volumeClaimTemplate`:

```text
$ kubectl get pvc -l app=webnote
content-webnote-0   Bound   ...   1Gi   standard
content-webnote-1   Bound   ...   1Gi   standard
content-webnote-2   Bound   ...   1Gi   standard
```

Pod placement was no longer confined to one node — `webnote-0` and
`webnote-2` landed on `worker-node-1`, `webnote-1` on `worker-node-2` — since
each ordinal owns its own volume.

DNS resolution of the headless Service returned all three Pod addresses in
one query, and the per-Pod name resolved to exactly one:

```text
$ kubectl exec client -- wget -qO- http://webnote-1.webnote.dso202-practical-02.svc.cluster.local
<h2>webnote-1</h2>
created: 2026-09-07T16:12:31Z on worker-node-2
started: 2026-09-07T16:12:31Z on worker-node-2
```

A note written by hand into `webnote-0`'s volume was visible from `webnote-0`
and absent from `webnote-1`, confirming per-ordinal storage is private.
Deleting `webnote-1` and waiting for its replacement showed all four
StatefulSet guarantees at once: the same name, the same claim (its age
spanning the deletion), the original `created:` timestamp unchanged, and a
new IP address with a new `started:` line appended:

```text
$ kubectl exec client -- wget -qO- http://webnote-1.webnote.dso202-practical-02.svc.cluster.local
<h2>webnote-1</h2>
created: 2026-09-07T16:12:31Z on worker-node-2
started: 2026-09-07T16:12:31Z on worker-node-2
started: 2026-09-07T16:21:52Z on worker-node-2
```

(`evidence/stage5-*.txt`)

### 3.7 Stage 6: Scaling, retention, and ordered updates

Scaling to four replicas created a fourth claim (`content-webnote-3`)
automatically. Scaling back to two left both `webnote-2` and `webnote-3`
Terminating briefly before settling, and their claims were retained rather
than deleted (`whenScaled: Retain`):

```text
$ kubectl get pvc -l app=webnote
content-webnote-0 ... content-webnote-1 ... content-webnote-2 ... content-webnote-3
```

Four claims, two Pods. Scaling back up to three, `webnote-2`'s replacement
reclaimed its original volume — the `created:` timestamp from Stage 5 came
back exactly (`2026-09-07T16:14:35Z`), proving the ordinal, not the Pod, is
what links a replica to its data. (One transient point captured directly in
`evidence/stage6-scale-back-reclaim.txt`: the very first `wget` immediately
after `kubectl wait --for=condition=Ready` returned `Connection refused`,
even though the readiness condition had already reported met. A repeat of
the same command a moment later succeeded. `kubectl describe pod` showed the
container had genuinely just started — Ready and "accepting connections"
are evidently not perfectly simultaneous for a container whose main process
takes a moment to bind its listening socket after starting.)

The partitioned rollout was carried out by editing the committed manifest,
not by `kubectl patch`: `rollingUpdate.partition` set to `2` and the image
bumped to `nginx:1.31-alpine`. Only ordinal 2 updated:

```text
$ kubectl get pods -l app=webnote -o custom-columns=NAME:.metadata.name,IMAGE:.spec.containers[0].image
webnote-0   nginx:1.30-alpine
webnote-1   nginx:1.30-alpine
webnote-2   nginx:1.31-alpine
```

Returning `partition` to `0` completed the rollout in descending order; all
three Pods finished on `nginx:1.31-alpine`, and `webnote-0`'s `created:`
timestamp — and even the hand-written note from Stage 5 — survived the
image change untouched, with a new `started:` line appended after it.

Deleting the StatefulSet itself removed every Pod but none of the four
claims; recreating it brought the workload back with the original Stage 5
`created:` timestamp still present in `webnote-1`'s file.

(`evidence/stage6-*.txt`)

### 3.8 Stage 7: PostgreSQL

The Secret, both Services, and the StatefulSet were applied in order.
`postgres-0` reached `1/1 Ready` and its log confirmed a clean first start
on PostgreSQL 18.6:

```text
LOG:  starting PostgreSQL 18.6 on x86_64-pc-linux-musl, ...
LOG:  database system is ready to accept connections
```

`PGDATA` resolved to `/var/lib/postgresql/18/docker`, a version-numbered
subdirectory of the mount point, confirming the version-18-specific layout
the guide describes:

```text
$ kubectl exec postgres-0 -- sh -c 'echo "$PGDATA"; ls /var/lib/postgresql'
/var/lib/postgresql/18/docker
18
```

The volume's reclaim policy was `Retain`, inherited from the `dso202-retain`
class named in the claim template, not from any default. A `tasks` table was
created and three rows inserted. Deleting `postgres-0` and waiting for its
replacement, the row count was unchanged:

```text
$ kubectl exec postgres-0 -- psql -U taskuser -d tasktracker -c "SELECT count(*) FROM tasks;"
 count
-------
     3
(1 row)
```

The recovery log confirmed initialisation was skipped because the data
directory already held a database (worded slightly differently from the
guide's example — "PostgreSQL Database directory appears to contain a
database; Skipping initialization" rather than the absence of an
"init process complete" line — but functionally identical evidence of the
same behaviour, from the currently shipping image's entrypoint script).
Both Service DNS names resolved correctly: `postgres` to its ClusterIP,
`postgres-0.postgres-headless` directly to the Pod's address.

(`evidence/stage7-*.txt`)

### 3.9 Stage 8: Cleanup, and the cost of Retain

Evidence was captured before any deletion, including a full `pg_dump` of
`tasktracker` (`evidence/tasktracker-dump.sql`, 100 lines, non-empty).
Deleting both StatefulSets and both remaining Pods left `kubectl get pods`
reporting nothing, while `kubectl get pvc` still listed six claims — proof
that `kubectl delete -f manifests/` can never remove a StatefulSet-generated
claim, since none was ever declared in a manifest.

`kubectl delete pvc --all` made the two reclaim policies diverge exactly as
designed: the four `standard`-class claims and their PVs (and their node
directories) were fully removed, after the same brief asynchronous delay
observed in Stage 3, while the two `Retain`-class volumes (the static PV and
the PostgreSQL data volume) became `Released` and kept every byte, including
the `tasks` table. Deleting the released static PV object removed only the
API entry — the PostgreSQL data directory was confirmed still present on the
node afterwards. The cluster was then deleted:

```text
$ kind delete cluster --name dso202-p2
Deleting cluster "dso202-p2" ...
Deleted nodes: ["dso202-p2-worker2" "dso202-p2-control-plane" "dso202-p2-worker"]
$ kind get clusters
No kind clusters found.
```

The final asymmetry was confirmed directly: with the cluster and every node
gone, the PostgreSQL data directory (dynamically provisioned, therefore
inside a node) is unrecoverable, while `/tmp/dso202-p2-storage/pv-web-static/ledger.txt`
(statically provisioned on the host, never inside the cluster) still holds
all three lines written across the whole practical.

(`evidence/stage8-*.txt`, `evidence/final-state-*.txt`, `evidence/tasktracker-dump.sql`)

## 4. Analysis

**1. Why did the Stage 3 claim start `Pending` while the Stage 2 claim bound
immediately?**
The field responsible is `volumeBindingMode` on the StorageClass. The
`standard` class used in Stage 3 sets `WaitForFirstConsumer`, so the control
plane refuses to choose or create storage until it knows which node the
consuming Pod will be scheduled to — choosing earlier risks creating a
volume on a node the Pod can never reach. The `manual` name in Stage 2 is
not a real StorageClass at all (confirmed with `kubectl get storageclass
manual` returning `NotFound`), so no binding mode ever applied; the claim
was matched directly against an already-`Available` PV by capacity, access
mode and class-name label.

**2. Which object field decided that Stage 2's data survived deletion and
Stage 3's did not, and who would set it?**
`reclaimPolicy` on the object that provisioned the volume. Stage 2's PV was
created by hand with `persistentVolumeReclaimPolicy: Retain` set directly on
it. Stage 3's PV was auto-generated by the `standard` StorageClass, which
sets `reclaimPolicy: Delete`; the claim itself carries no such field. In a
real organisation this value is chosen by whoever authors the StorageClass —
typically a platform or infrastructure team — long before any application
team creates a claim against it, which is exactly why the class name a
developer picks matters far more than it looks.

**3. Why were all three Stage 4 replicas scheduled onto one node, and what
would a managed cloud cluster have done instead?**
The Deployment names one PersistentVolumeClaim once in its Pod template,
and every replica uses that same template, so all three replicas mount the
identical PVC. That claim is bound to one PV, and `local-path-provisioner`
backs a PV with a literal directory on one specific node's filesystem
(observed directly: the claim's underlying PV constrains scheduling via
node affinity, exactly as Stage 2's static PV did). The scheduler therefore
has no choice but to place every replica on that one node. On a managed
cloud cluster the PV would instead be a network-attached zonal disk, which
most CSI drivers only allow one node to attach at a time; replicas the
scheduler tried to place on a different node would fail with a multi-attach
error and never start, rather than silently succeeding as they did here.

**4. Fully qualified DNS name of `webnote`'s second replica, and every
object required for it to resolve?**
`webnote-1.webnote.dso202-practical-02.svc.cluster.local`. It requires: the
`webnote` StatefulSet (which gives the Pod the name `webnote-1` and sets
`serviceName: webnote`), the headless Service `webnote` itself
(`clusterIP: None`, so per-Pod DNS is published at all), and the Pod
`webnote-1` being `Ready` (an unready Pod's address is not published by
default, since `publishNotReadyAddresses` was not set).

**5. What happened to the claims as `webnote` was scaled 3→4→2→3, and which
two fields governed it, with their defaults?**
Scaling up to four created a fourth claim (`content-webnote-3`) via the
`volumeClaimTemplate`. Scaling down to two terminated ordinals 3 and 2 but
left all four claims bound, because `persistentVolumeClaimRetentionPolicy.whenScaled`
was `Retain` (also the field's default). Scaling back to three recreated
`webnote-2` and reattached the same `content-webnote-2` claim rather than
provisioning a new one — proven by the `created:` timestamp returning
unchanged. The second field, `whenDeleted`, was exercised later in Stage 6
when the whole StatefulSet was deleted: also `Retain` (also the default),
which is why all four claims remained after the controller itself was gone.

**6. Why does Listing 16 mount the volume at `/var/lib/postgresql` rather
than at the data directory, and what fails if it doesn't?**
From PostgreSQL 18 onward, the official image places its data directory in
a version-numbered subdirectory (`/var/lib/postgresql/18/docker`, confirmed
directly from `$PGDATA` in this run) of the path the volume is mounted at.
`initdb` refuses to initialise a directory that already contains entries —
and a freshly provisioned volume commonly does contain entries the volume
driver itself placed there (e.g. `lost+found`, or nothing at all, depending
on the backend). Mounting the volume directly at the data directory would
therefore either fail outright (`initdb` sees a non-empty directory it
didn't create) or succeed only by accident on a backend that happens to
provision an empty directory — behaviour that is unreliable across storage
backends. Mounting one level above lets `initdb` create the version-numbered
subdirectory itself, inside an otherwise-empty mount point, which works
identically regardless of what the volume driver leaves behind.

**7. Two things a StatefulSet does not provide for a database, and what
does provide each in production?**
First, replication: three StatefulSet replicas produce three entirely
independent volumes and three unrelated data sets (demonstrated directly in
Stage 4, where three Deployment replicas shared one volume instead — the
opposite failure — and nothing in either controller establishes a
replication relationship between members). Real replication and leader
election for a specific database is the job of an Operator (Unit II 2.4).
Second, backup: a Retain-policy volume that survives Pod and even
StatefulSet deletion is not a backup, because one mistaken `kubectl delete
pv` (or a lost node) destroys it entirely. A real backup is a copy held
outside the cluster, which is exactly why Stage 8 captured
`evidence/tasktracker-dump.sql` with `pg_dump` before any cleanup — the
logical dump is the backup, the retained volume is not.

**8. Why were the two Stage 8 PVs `Released` rather than `Available`, and
what must an administrator do to reuse that storage?**
`Released` is the `Retain` reclaim policy working exactly as designed:
Kubernetes will not hand a volume that may still hold one workload's data to
the next claim that asks for storage, even after the original claim is
gone — reusing it automatically could silently leak one tenant's data into
another's Pod. An administrator must act deliberately: either delete the PV
object outright (as Stage 2 and Stage 8 both did, which deletes only the API
object and leaves the underlying directory on the node or host untouched),
or clear the PV's `claimRef` field so it returns to `Available` and can bind
a new claim while keeping its existing data intact.

## 5. Reflection

The most instructive obstacle in this practical was not in the Kubernetes
objects at all — it was the same class of environment fault noted in the
Practical 1 report, but this time it stalled the very first StatefulSet:
`webnote-1`'s `nginx` container sat in `ImagePullBackOff` because this
host's route to some Docker Hub CDN edges over IPv6 is unusable
(`connect: network is unreachable`), while the host itself pulls the exact
same image over IPv4 without any trouble. Recognising it as the same fault
family from Practical 1 meant not wasting time suspecting the manifest.
Fixing it properly this time meant generalising the workaround to every
image the whole practical needed, up front, rather than reacting to it once
per Pod: pull each image on the host, then inject it into every node
container's containerd store directly. The first attempt at this used
kind's own documented tool, `kind load docker-image`, which failed with
`ctr: content digest ... not found` — traced to this Docker installation
using the containerd image-store backend, which records a multi-platform
manifest list on disk while only ever pulling the current platform's actual
layer content, so kind's `--all-platforms` import goes looking for blobs
that were never fetched. Piping a single-platform `docker save` tarball
straight into `ctr images import` (skipping `--all-platforms` entirely)
worked cleanly on every node. This was diagnosed by reading `docker info`'s
`driver-type` field rather than guessing, after the first two workaround
attempts (`kind load docker-image`, then a `docker cp` into the node
container, which silently reported success while copying nothing) both
failed for reasons that were not obvious from their error messages alone.

A second, smaller pattern repeated twice: after deleting a PVC whose class
has `reclaimPolicy: Delete`, the underlying PV did not disappear instantly.
It passed through a brief `Released` phase — with the directory still
present on the node — before `local-path-provisioner`'s asynchronous cleanup
actually removed both, roughly five to ten seconds later. The guide's
example output shows this as instantaneous; capturing it as a single
`kubectl get pv` immediately after deletion would have made the reclaim
policy look like it hadn't worked. Waiting a short, deliberate interval
before treating an absence as confirmed avoided drawing the wrong
conclusion, and is now something I'd build into any script that automates
this kind of check rather than assume synchronously.

If I were repeating this practical, I would pre-load every container image
before Stage 1 rather than discovering the network fault mid-StatefulSet, since
by that point a partially-created StatefulSet is already sitting in a mixed
state that takes longer to reason about than a Pod that simply hasn't been
created yet.

One thing that remains unclear to me: in Stage 6, the very first request to
a freshly `Ready` Pod (`webnote-2`, immediately after `kubectl wait
--for=condition=Ready`) returned `Connection refused` before an identical
request a few seconds later succeeded. `kubectl describe pod` showed nothing
unusual — the container had simply just started. I don't yet fully
understand the precise gap between the kubelet reporting a Pod condition
`Ready` and the container's own process being bound and listening on its
port, and would want to read how the default (absent, in this manifest)
readiness probe behaves versus an explicit one before relying on
"Ready" as a synonym for "accepting connections" in a script again.

## 6. References

- kind configuration reference: https://kind.sigs.k8s.io/docs/user/configuration/ (accessed 2026-09-07)
- Kubernetes Persistent Volumes concepts: https://kubernetes.io/docs/concepts/storage/persistent-volumes/ (accessed 2026-09-07)
- Kubernetes StatefulSets concepts: https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/ (accessed 2026-09-07)
- rancher.io/local-path-provisioner (used by kind for its built-in StorageClasses): https://github.com/rancher/local-path-provisioner (accessed 2026-09-07)
- PostgreSQL official Docker image documentation: https://hub.docker.com/_/postgres (accessed 2026-09-07)
- containerd `ctr images import` reference, consulted while diagnosing the multi-platform import failure: https://github.com/containerd/containerd/blob/main/docs/cri/config.md (accessed 2026-09-07)
