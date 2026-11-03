# Challenge prediction (written BEFORE running `kubectl kustomize` on the sandbox overlay)

| Field | Before (no prefix) | Predicted with `namePrefix: sandbox-` |
| --- | --- | --- |
| Deployment `metadata.name` | `webapp` | `sandbox-webapp` |
| Service `metadata.name` | `webapp` | `sandbox-webapp` |
| ConfigMap `metadata.name` | `web-content-<hash>` | `sandbox-web-content-<hash>` (prefix before the name, hash still last) |
| Deployment `volumes[].configMap.name` (reference) | `web-content-<hash>` | `sandbox-web-content-<hash>`, matching the ConfigMap exactly |
| Namespace `metadata.name` | `webapp-sandbox` | **unsure**: guess it stays `webapp-sandbox`, since the `namespace:` field must still point at it |
| `metadata.namespace` on every object | `webapp-sandbox` | unchanged, `webapp-sandbox` |
| Labels, Deployment selector, Service selector | `app.kubernetes.io/*` | unchanged: a prefix renames objects, not label values |
| Container name `nginx`, volume name `content`, port name `http` | – | unchanged: these are names inside a pod spec, not object references |
| Runtime: ReplicaSet / Pod names | `webapp-<rs-hash>-<id>` | `sandbox-webapp-<rs-hash>-<id>` (derived from the Deployment name) |

# Comparison with the rendered output (`evidence/challenge-sandbox.txt`)

| Field | Predicted | Rendered / observed | Match |
| --- | --- | --- | --- |
| Deployment name | `sandbox-webapp` | `sandbox-webapp` | yes |
| Service name | `sandbox-webapp` | `sandbox-webapp` | yes |
| ConfigMap name | `sandbox-web-content-<hash>` | `sandbox-web-content-8ddgb58854` | yes |
| Deployment's ConfigMap volume reference | rewritten to match | `sandbox-web-content-8ddgb58854` | yes |
| Namespace name | unsure, guessed unchanged | `webapp-sandbox` (not prefixed) | yes |
| `metadata.namespace` | `webapp-sandbox` | `webapp-sandbox` | yes |
| Labels and selectors | unchanged | unchanged | yes |
| Container / volume / port names | unchanged | `nginx` / `content` / `http` | yes |
| ReplicaSet / Pod names | `sandbox-webapp-...` | `sandbox-webapp-7fb5f85cfc`, `sandbox-webapp-7fb5f85cfc-62q9w` | yes |
| EndpointSlice | not predicted | `sandbox-webapp-n9jv8`, named after the renamed Service | (extra) |

The pod became Ready and the page was served through `http://sandbox-webapp/`.
That shows the renamed Service still selects the pods, and the renamed
ConfigMap reference still resolves.
