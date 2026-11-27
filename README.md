# DSO202: Scaling, Orchestration, Monitoring & Observability

Practical submissions for DSO202, BE in Software Engineering.

**Student:** Kinley Palden

## Repository structure

```text
DSO202/
└── Practicals/
    ├── Practical_1/dso202-practical-01/    # kind cluster and core Kubernetes objects
    ├── Practical_2/dso202-practical-02/    # persistent storage and StatefulSets
    ├── Practical_4/dso202-practical-04/    # GitOps with Argo CD
    ├── Practical_5/dso202-practical-05/    # Kustomize
    └── Practical_6/dso202-practical-06/    # Helm
```

Each practical's submission lives in a
`Practicals/Practical_N/dso202-practical-0N/` subfolder and follows the same
layout:

```text
dso202-practical-0N/
├── README.md       # what the practical covers, versions, rebuild and cleanup commands
├── cluster/        # kind cluster config (each practical has its own cluster)
├── ...             # manifests, chart, overlays or Argo CD files, depending on the practical
├── evidence/       # recorded command output (*.txt)
│   └── screenshots/    # terminal-style PNGs rendered from the .txt files
├── scripts/        # make-screenshots.py (not in Practical 1)
└── report/         # the practical report
```

Every report has the same sections: Objective, Environment, Procedure and
Observations, Analysis, Reflection, and References.

The practical guide files (the assignment briefs) are kept locally next to
each `Practical_N/` folder for reference. They are listed in `.gitignore`
and are not published to this repository.

## Practicals

| # | Topic | Status |
| --- | --- | --- |
| 1 | Local Kubernetes cluster with kind: core kubectl operations, Namespaces, ResourceQuota/LimitRange, Pods, Deployments, Services | Complete: [Practicals/Practical_1/dso202-practical-01/](Practicals/Practical_1/dso202-practical-01/) |
| 2 | Persistent storage: static and dynamic PersistentVolumes, reclaim policies, StatefulSets with headless Services, and PostgreSQL on a StatefulSet | Complete: [Practicals/Practical_2/dso202-practical-02/](Practicals/Practical_2/dso202-practical-02/) |
| 3 | Not available (no guide published for this repository) | — |
| 4 | GitOps with Argo CD: Application with automated sync, prune and self-heal; scaling through Git, drift correction and pruning | Complete: [Practicals/Practical_4/dso202-practical-04/](Practicals/Practical_4/dso202-practical-04/) |
| 5 | Kustomize: a base with dev, staging, prod and qa overlays, ConfigMap generators and hash-triggered rollouts, patches | Complete: [Practicals/Practical_5/dso202-practical-05/](Practicals/Practical_5/dso202-practical-05/) |
| 6 | Helm: the podinfo release lifecycle and a `webapp` chart written from scratch, with values per environment, validation, upgrade, rollback and `helm test` | Complete: [Practicals/Practical_6/dso202-practical-06/](Practicals/Practical_6/dso202-practical-06/) |

Practical 4 syncs its application from a separate public repository,
[Kinley-pal8/dso202-gitops-demo](https://github.com/Kinley-pal8/dso202-gitops-demo).

## Tools

| Tool | Version |
| --- | --- |
| Docker | 29.7.2 (Practicals 1 and 2), 29.9.1 (Practicals 4 to 6), on Kali GNU/Linux Rolling |
| kind | v0.32.0 |
| kubectl | v1.36.3 |
| Kubernetes (clusters) | v1.36.1 |
| Argo CD | v3.5.7 (Practical 4) |
| Helm | v4.3.1 (Practical 6) |

Exact versions for each practical are in its own README and report.

## Running a practical

Each practical's `README.md` has the exact commands to rebuild that
practical's environment from nothing and to tear it down again. Each
practical uses its own kind cluster (`dso202` for Practical 1, then
`dso202-p2`, `dso202-p4`, `dso202-p5` and `dso202-p6`), so they do not
interfere with each other.

To regenerate a practical's screenshots from its evidence (needs Python 3
and Firefox):

```bash
cd Practicals/Practical_N/dso202-practical-0N
python3 scripts/make-screenshots.py
```
