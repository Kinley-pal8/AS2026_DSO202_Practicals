# DSO202 Practical 4 Report

**Student:** Kinley Palden
**Date:** 04/11/2026

## 1. Objective

The purpose of this practical was to move from deploying with `kubectl` to
deploying with GitOps, where a Git repository is the single source of truth
and an agent inside the cluster pulls changes from it:

1. install Argo CD on a kind cluster and reach its API server;
2. put the desired state of a small web application (a Deployment and a
   Service) in a public GitHub repository;
3. declare an Argo CD `Application` that syncs that repository
   automatically, with `prune` and `selfHeal` enabled;
4. test the three GitOps behaviours the guide sets out: a Git commit changes
   the cluster, a manual change to the cluster is undone, and a manifest
   deleted from Git is deleted from the cluster.

## 2. Environment

| Field | Value |
| --- | --- |
| Operating system | Kali GNU/Linux Rolling (kernel 7.1.5) |
| Docker version | 29.9.1 |
| kind version | v0.32.0 |
| kubectl version | v1.36.3 (client) |
| Cluster Kubernetes version | v1.36.1 (cluster `dso202-p4`, 1 control plane + 2 workers) |
| Argo CD | v3.5.7 (server and `argocd` CLI) |
| GitOps repository | https://github.com/Kinley-pal8/dso202-gitops-demo (public) |
| Application image | `nginxdemos/hello:plain-text` |

```text
$ argocd version
argocd: v3.5.7+6d73296
argocd-server: v3.5.7
  Kustomize Version: v5.8.1 2026-02-09T16:15:27Z
  Helm Version: v4.2.1+gd591a19
  Kubectl Version: v0.36.1
```

The guide says to reuse the `dso202` cluster. A cluster with that name
already exists on this machine but was built differently from Practical 1,
so it was left untouched. A new cluster, `dso202-p4`, was created from the
Practical 1 listing (only the name changed), and every command ran against a
kubeconfig containing that cluster alone.

The Argo CD web UI was not used. The `argocd` CLI talks to the same API
server (`argocd-server`), and `argocd app get` shows the same resource tree,
sync status and health as the UI. `--refresh` does what the UI's Refresh
button does.

## 3. Procedure and Observations

### 3.1 Module 4: Cluster and Argo CD installation

The cluster came up with nodes `control-plane`, `worker-node-1` and
`worker-node-2`, matching the guide's expected output apart from the
Kubernetes version (v1.36.1 here, v1.31.0 in the guide).

Installing Argo CD with the guide's command, a client-side
`kubectl apply -f .../stable/manifests/install.yaml`, created every object
except one CRD:

```text
The CustomResourceDefinition "applicationsets.argoproj.io" is invalid:
metadata.annotations: Too long: may not be more than 262144 bytes
```

A client-side apply stores the entire object in the
`kubectl.kubernetes.io/last-applied-configuration` annotation. The
ApplicationSet CRD's schema is larger than the 256 KiB limit on annotations.
The pods still became Ready, so `kubectl wait` passed and the failure was
easy to miss. Only `kubectl get crd` (two `argoproj.io` CRDs instead of
three) and the ApplicationSet controller's log (`no matches for kind
"ApplicationSet"`) showed it.

The fix is the method Argo CD's own install documentation uses, a
server-side apply. It tracks field ownership in `managedFields` rather than
in an annotation:

```text
$ kubectl apply -n argocd --server-side --force-conflicts -f .../install.yaml
customresourcedefinition.apiextensions.k8s.io/applicationsets.argoproj.io serverside-applied
```

After the ApplicationSet controller was restarted, all three CRDs existed
and all seven Argo CD pods were Running. `--force-conflicts` was needed
because the earlier client-side apply had already claimed the fields of
every other object.

Access followed the guide. The initial `admin` password was read from the
`argocd-initial-admin-secret` Secret (masked in the evidence), and
`kubectl port-forward svc/argocd-server -n argocd 8080:443` was left running.
`https://localhost:8080/` returned HTTP 200 with `<title>Argo CD</title>`
and a self-signed certificate (`issuer: O=Argo CD`). This self-signed
certificate is the reason for the browser warning the guide describes and
for `--insecure` on `argocd login`.

Screenshots: `step0-versions`, `step1-cluster-create`, `step2-argocd-install-crd-error`,
`step2-argocd-crd-missing`, `step2-argocd-server-side-fix`,
`step3-access-ui`, `step3-argocd-cli`.

### 3.2 Module 5 Step 1: The GitOps repository

The public repository `dso202-gitops-demo` was created on GitHub with a
README and cloned. The guide is inconsistent here: it creates
`dso202-gitops-demo` but clones `k8s-gitops-demo`. The name that was
created was used everywhere. `manifests/deployment.yaml` (2 replicas of
`nginxdemos/hello:plain-text`) and `manifests/service.yaml` (ClusterIP,
port 80) were copied from the guide unchanged. They were committed as
`ecedf45 Initial deployment with 2 replicas`. The push used HTTPS with a
GitHub personal access token, kept in git's in-memory credential cache for
one hour so that the later experiment pushes did not prompt again.

Screenshots: `m5-step1-manifests`, `m5-step1-commit-push`.

### 3.3 Incident: the host clock moved backwards

Between installing Argo CD and registering the Application, the host
restarted overnight, and when it came back its clock was about 5.5 hours
behind where it had been. The kind containers restarted, but the cluster did
not fully recover. This took two rounds to diagnose.

**Argo CD pods.** `argocd-server` was in `CreateContainerError` and
`argocd-redis` was `Unknown`. The events said `failed to reserve container
name ... check if another CreateContainer request is in progress`, and pod
restart times showed as `<invalid> ago` (in the future). Deleting every pod
in `argocd` let their controllers recreate them cleanly.

**Cluster DNS.** That looked like the end of it, but after the Application
was applied it stayed at sync status `Unknown` with a `ComparisonError`:

```text
dns: A record lookup error: lookup argocd-repo-server on 10.96.0.10:53:
read udp 10.244.2.8:56721->10.96.0.10:53: read: connection refused
```

Module 6.1 of the guide says a `ComparisonError` means the repository URL or
path is wrong. Here the cause was in the cluster. The application controller
could not even resolve the name of the repo server. Both CoreDNS pods were
`0/1 Ready`, and their log was a stream of `failed to list *v1.Service:
Unauthorized`. kube-proxy and kindnet were logging the same error (more than
60 times in five minutes each). The service-account tokens projected into
these pods had been issued before the clock went back. They now looked
issued in the future, so the API server rejected them. The kubelet would
only renew them once they neared expiry, which by the new clock was hours
away. Deleting the CoreDNS, kube-proxy and kindnet pods gave the replacements
fresh tokens. The count of `Unauthorized` errors fell to 0, and the
Application synced 4 seconds after a refresh.

Screenshots: `incident-argocd-pods`, `incident-coredns-tokens`,
`incident-kube-proxy-kindnet`. Full output is in
`evidence/incident-clock-jump-recovery.txt`.

### 3.4 Module 5 Step 2: Registering the Application

`argocd/argocd-app.yaml` is the guide's Application with `repoURL` set to
`https://github.com/Kinley-pal8/dso202-gitops-demo.git`. Once DNS worked,
Argo CD created the `demo-app` namespace (`CreateNamespace=true`), the
Service and the Deployment:

```text
Sync Policy:        Automated (Prune)
Sync Status:        Synced to HEAD (ecedf45)
Health Status:      Healthy

GROUP  KIND        NAMESPACE  NAME           STATUS   HEALTH   HOOK  MESSAGE
       Namespace              demo-app       Running  Synced         namespace/demo-app created
       Service     demo-app   webapp-svc     Synced   Healthy        service/webapp-svc created
apps   Deployment  demo-app   webapp-deploy  Synced   Healthy        deployment.apps/webapp-deploy created
```

The two pods were spread across `worker-node-1` and `worker-node-2`. A
`wget` from a pod inside the cluster through `webapp-svc` returned the
`nginxdemos/hello` text page naming the serving pod. Argo CD had marked the
Deployment as its own with the annotation
`argocd.argoproj.io/tracking-id: my-webapp:apps/Deployment:demo-app/webapp-deploy`.
It applied the Deployment with a client-side `kubectl apply`, so the object
also carries `last-applied-configuration`.

In the `wget` output the response appears twice. `kubectl run -i` could not
attach before the short-lived container exited, so it printed the logs as
well. Both copies have the same Request ID, so only one request was made.

Screenshots: `m5-step2-apply`, `m5-step2-synced`, `m5-step2-resources`.

### 3.5 Experiment 1: Git as the single source of truth

`replicas: 2` was changed to `replicas: 4` in the local clone, committed as
`283f538 Scale webapp to 4 replicas` and pushed. Immediately after the push,
Argo CD still reported `Synced to HEAD (ecedf45)`. It had not looked at
GitHub yet. It polls every 120 seconds plus up to 60 seconds of random
jitter, so at most 3 minutes (the `timeout.reconciliation` setting in the
`argocd-cm` ConfigMap). A refresh made it fetch the new commit:

```text
$ argocd app get my-webapp --refresh
Sync Status:        OutOfSync from HEAD (283f538)
apps   Deployment  demo-app   webapp-deploy  OutOfSync  Healthy
```

Automated sync applied it straight away. Within 8 seconds the app was
`Synced to HEAD (283f538)` with four pods. The two original pods kept
running, and two new pods were added by the same ReplicaSet
(`webapp-deploy-6bd9c658d4`). Changing `replicas` does not change the pod
template, so this was a scale, not a rollout. `argocd app history` gained
a second entry for `283f538`.

Screenshots: `m5-exp1-commit-push`, `m5-exp1-refresh-sync`.

### 3.6 Experiment 2: Configuration drift and self-healing

The guide's "rogue admin" command was run, and the Deployment was sampled
once a second:

```text
$ kubectl scale deployment webapp-deploy -n demo-app --replicas=1; for i in ...
deployment.apps/webapp-deploy scaled
03:08:38  spec.replicas=1 ready=1  app=OutOfSync
03:08:39  spec.replicas=4 ready=4  app=Synced
03:08:40  spec.replicas=4 ready=4  app=Synced
```

The guide says "within 5 seconds". Here it took about one second: Argo CD
watches the live objects, so it saw the drift at once, without waiting for a
poll. Self-heal did not restore the pods that were removed. The ReplicaSet
events show three pods deleted (`6lgck`, `gqq42`, `z66bn`) and three new ones
created (`cpsph`, `9p4hh`, `bslgq`). Only `zjhsq` survived. A manual scale-down
therefore still costs a restart of most of the pods. GitOps restores the
declared state, not the previous pods. `argocd app history` did not change:
the self-heal re-applied the revision that was already deployed, and no new
entry was added for it.

Screenshots: `m5-exp2-self-heal`, `m5-exp2-after`.

### 3.7 Experiment 3: Automatic pruning and rollback by revert

`manifests/service.yaml` was removed with `git rm`, committed as
`817c081 Remove webapp-svc` and pushed. After a refresh, Argo CD showed the
Service as `OutOfSync`, because it still existed in the cluster but no longer
in Git. Six seconds later:

```text
Sync Status:        Synced to HEAD (817c081)
       Service     demo-app   webapp-svc     Succeeded  Pruned         pruned
apps   Deployment  demo-app   webapp-deploy  Synced     Healthy        deployment.apps/webapp-deploy unchanged

$ kubectl get svc,endpointslices -n demo-app
No resources found in demo-app namespace.
```

The Service's EndpointSlice disappeared with it. The Deployment, still in
Git, was left alone, with 4/4 pods.

For the optional step, `git revert --no-edit HEAD` created
`410d6d7 Revert "Remove webapp-svc"`, which put `service.yaml` back. After
a push and refresh, Argo CD reported the Service as `Missing` and then
recreated it (`service/webapp-svc created`), and `wget` through it worked
again. The restored Service is a new object. Its ClusterIP changed from
`10.96.103.161` to `10.96.23.174`. Clients that use the DNS name are not
affected, but anything that had stored the IP would break. The application
history ended with four entries, one per commit Argo CD had deployed:
`ecedf45`, `283f538`, `817c081`, `410d6d7`. (After the practical the
repository's history was rewritten to carry the student's own author
details. The contents are unchanged, but the IDs on GitHub are now
`aa66bf3`, `6bf0dfc`, `274dc64` and `41e2f57`; see
`evidence/note-git-history-rewrite.txt`.)

Screenshots: `m5-exp3-prune`, `m5-exp3-revert`, `final-state`.

### 3.8 Cleanup

The guide's cleanup command, `kind delete cluster --name dso202`, would have
deleted the other, pre-existing cluster. Only `dso202-p4` was deleted.
Before that, the Application was deleted. Its Deployment, ReplicaSet, pods
and Service all kept running. The Application had no
`resources-finalizer.argocd.argoproj.io` finalizer, so Argo CD did not
cascade the delete. The `demo-app` namespace was removed by hand.
Afterwards `kind get clusters` listed only `dso202`.

Screenshot: `step-cleanup`.

## 4. Analysis

**Push versus pull.** Throughout the experiments, nothing outside the cluster
held cluster credentials. GitHub was only read from (anonymously, since the
repository is public), and the only credential used was a GitHub token for
the push from the laptop. In a push-based pipeline the CI server would need
a kubeconfig able to change `demo-app`. The cost of pull is latency. A
commit is not applied until Argo CD next polls, up to 3 minutes later. In
Experiment 1 the app sat at `Synced to HEAD (ecedf45)` after the new commit
was already on GitHub. A refresh or a webhook removes that delay.

**Reconciliation.** Argo CD behaved as the guide's "controller extended to
Git" description says. Experiments 1 and 2 are the same loop with a
different source of change. In Experiment 1 Git moved and the cluster was
brought into line. In Experiment 2 the cluster moved and was brought back
into line with Git. Inside the cluster, the ReplicaSet controller did the
actual pod work in both cases. Argo CD only changed `spec.replicas`.

**The two status axes.** Sync status and health are independent, and every
state in the experiments could be explained with them.
`OutOfSync`/`Healthy` meant Git had changed but the running pods were fine.
The Service showed `OutOfSync`/`Missing` before the revert synced. During
the incident, `Unknown`/`Healthy` meant Argo CD could not compute the
desired state at all, while the last-known resources were still healthy.

**Prune is a deliberate opt-in.** Deleting a file from Git deleting a
running object is powerful and dangerous. A mistaken `git rm` or a bad merge
removes production resources within seconds, and the Service came back as a
different object with a new IP. That is why `prune` defaults to off. It is
also why the guide's suggestion of `git revert` is the right way back: the
undo is itself a reviewed, logged commit.

**Git history as the audit log.** At the end, `git log` and
`argocd app history` told the same four-step story. Each deployed revision
is a commit hash with an author and a message. The self-heal in Experiment 2
appears in neither, though. The manual `kubectl scale` and its reversal
left no trace in Git, and only the cluster's events and Argo CD's
operation state showed it. Drift that is corrected is not recorded as
history.

**Troubleshooting table versus reality.** The guide's Module 6.1 links
`ComparisonError` to repository problems. In this run the same condition came
from cluster DNS failing, so the message text has to be read, not just the
condition type. Similarly, the CRD install error was printed only once, in
the middle of a long apply, while every readiness check still passed.

## 5. Reflection

The three experiments were quick once everything worked: each took about ten
seconds from push or `kubectl` command to the cluster settling. Most of the
time in this practical went on two problems the guide does not mention.

The first was the CRD size limit. I learnt that `kubectl wait` on pods says
nothing about whether every object in a manifest was created. A missing CRD
does not stop pods from becoming Ready. It only makes the controller that
needs it log errors forever. Checking `kubectl get crd` against the expected
list would have caught it at once. Server-side apply is now my default for
large third-party manifests.

The second was the clock jump. I had not realised how much a Kubernetes
cluster depends on time moving forwards. Container runtime bookkeeping and
service-account tokens both assume it. The symptoms looked unrelated: a
container name conflict in one namespace, and a DNS "connection refused"
reported by Argo CD as a repository problem in another. Following the
`ComparisonError` text down to CoreDNS's `Unauthorized` log lines found the
real cause. Restarting pods so they got new tokens fixed it. On a real
cluster, this is why nodes run NTP and why a large clock step needs
attention.

Two smaller points changed how I think about GitOps. Self-heal returned the
replica count but not the pods themselves, so a manual change is not free
even when it is reverted. And deleting the Application did not delete the
application. Without the finalizer, Argo CD simply stops managing the
resources, which is safe but easy to misread when cleaning up.

If I were doing this again I would add a webhook or a shorter polling
interval for the demo instead of refreshing by hand. I would also add the
`resources-finalizer` to the Application so that cleanup is one step.

One thing remains unclear to me: how self-heal is timed and recorded. The
Argo CD documentation for automated sync says a self-heal sync is retried
after a "self-heal timeout (5 seconds by default)". The guide also says
"within 5 seconds". Yet in Experiment 2 the replica count was back to 4
about one second after my `kubectl scale`. I do not know whether the
5-second timeout only applies when an earlier self-heal attempt has
already been made, or whether something else triggered the first sync
immediately. The self-heal also left no entry in `argocd app history`, so
apart from the cluster's own events I could not find a record that the
drift had happened. I would want to read the application controller's
logs during a repeat of the experiment to see which of its decisions
produced each sync.

## 6. References

1. DSO202 Practical 4 guide, "GitOps and Argo CD Lab Guide" (course
   material, used throughout the practical).
2. Argo CD documentation, "Getting Started" (installs with server-side
   apply because the ApplicationSet CRD exceeds the annotation size limit): https://argo-cd.readthedocs.io/en/stable/getting_started/ (accessed 2026-11-27)
3. Argo CD documentation, "Automated Sync Policy" (`prune`, `selfHeal`):
   https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/ (accessed 2026-11-27)
4. Argo CD documentation, "App Deletion" (the resources finalizer):
   https://argo-cd.readthedocs.io/en/stable/user-guide/app_deletion/ (accessed 2026-11-27)
5. OpenGitOps, home page and the four GitOps principles: https://opengitops.dev/ (accessed 2026-11-27)
6. Kubernetes documentation, "Server-Side Apply":
   https://kubernetes.io/docs/reference/using-api/server-side-apply/ (accessed 2026-11-27)
7. Kubernetes documentation, "Service Accounts" (how Pods authenticate
   to the API server with service-account tokens): https://kubernetes.io/docs/concepts/security/service-accounts/ (accessed 2026-11-27)
