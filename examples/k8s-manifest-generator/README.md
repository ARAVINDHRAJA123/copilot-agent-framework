# Worked example: K8sManifestGen

A second filled-in copy of the template — this one adapted for **generating Kubernetes Deployment/Service manifests against a GKE cluster**. Read alongside `examples/config-generator/` (Cloud Run) to see how the same 11-agent pipeline maps onto a completely different platform and generation method.

## Scenario

A developer asks the Orchestrator to generate the manifest for a new Deployment. The pipeline:

1. **Analysis** — scopes which Deployment/Service, which namespace, what changed since the last version
2. **Generation** — runs `kustomize build overlays/<env>` for `dev`/`staging` into `output/` (never hand-authors final YAML)
3. **CodeReview** — quick check: no prod-cluster context, no secrets embedded in env vars, valid manifest schema
4. **Deliver** — preliminary manifest handed to the user immediately, marked *preliminary*
5. **DevelopmentReview** — confirms the output matches exactly what was asked (conformance)
6. **Testing** — runs `kubectl diff --dry-run=server -f` and builds an acceptance checklist (resource limits set, liveness/readiness probes present, correct image tag)
7. **HALT — human-apply gate** — a human reviews and runs `kubectl apply` themselves against the target cluster
8. **Deployment** — apply checklist + rollback notes (e.g. `kubectl rollout undo`) prepared for that human step
9. **RunAudit** — whole-run QA once the human confirms apply
10. **Memory** — logs the run for the next session's cache

## Placeholder mapping used here

| Placeholder | Value in this example |
|---|---|
| `{{SYSTEM_NAME}}` | `K8sManifestGen` |
| `{{VERSION}}` | `1.0` |
| `{{ARTIFACT}}` | Kubernetes Deployment/Service manifest |
| `{{PLATFORM}}` | Kubernetes (GKE) |
| `{{ENVIRONMENTS}}` | `dev, staging` |
| `{{PROD_ENV}}` | `prod` |
| `{{GENERATION_METHOD}}` | `kustomize build overlays/<env>` |
| `{{LIVE_MODE}}` / `{{OFFLINE_MODE}}` | `live` / `offline` |
| `{{STANDALONE_TRIGGER}}` | `one-off current pod resource usage/limits lookup` |
| `{{STANDALONE_AUTH}}` | `K8S_METRICS_API_TOKEN env var` |

See [framework.config.json](framework.config.json) for the config used to generate `.github/` and `AGENTS.md` via `scripts/init_framework.py`.

The standalone tool in this example handles a one-off pod resource usage/limits lookup — a task with its own auth (`K8S_METRICS_API_TOKEN`) that's unrelated to the manifest-generation pipeline, demonstrating the isolation pattern once more with a different credential shape.

## Why this example, alongside Cloud Run

The two examples deliberately differ on every axis that matters when adapting the template:

| | `config-generator` (Cloud Run) | `k8s-manifest-generator` (this one) |
|---|---|---|
| Generation method | `gcloud ... --format=export` (read-export) | `kustomize build overlays/<env>` (overlay render + server-side diff in Testing) |
| Artifact shape | Single service YAML | Multi-resource manifest (Deployment + Service) |
| Apply command | `gcloud run services replace` | `kubectl apply` |
| Rollback | Redeploy prior revision | `kubectl rollout undo` |

If your platform looks like neither, that's fine — the placeholder table in the root README is what you actually fill in; these two examples exist to show the pattern, not to be exhaustive.

## Try it

Point GitHub Copilot Chat (or any `.agent.md`-compatible runner) at this folder's `.github/agents/Orchestrator.agent.md` and ask:

> "Generate the manifest for the `checkout-api` Deployment in staging, 3 replicas."

It will run the delivery-first chain and stop at the human-apply gate — nothing reaches `prod` without you running `kubectl apply` yourself.
