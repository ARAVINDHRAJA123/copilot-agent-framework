# Worked example: CloudRunConfigGen

A filled-in copy of the template, adapted for one concrete scenario: **an agent pipeline that generates Google Cloud Run service YAML configs**, reviews them, tests them, and hands off to a human for deployment.

This directory shows what "adapt the placeholders" actually looks like in practice — clone `.github/` from here as a starting point if your use case is similar (generate a config/artifact from a live platform, gate it behind review, human applies to prod).

## Scenario

A developer asks the Orchestrator to generate a Cloud Run service config for a new microservice. The pipeline:

1. **Analysis** — scopes what's being asked (which service, which env, what changed)
2. **Generation** — runs `gcloud run services describe --format=export` against `dev`/`staging` (never hand-writes YAML)
3. **CodeReview** — quick check: no prod target, no secrets embedded, valid YAML
4. **Deliver** — preliminary config handed to the user immediately
5. **DevelopmentReview** — confirms the output matches exactly what was asked (conformance)
6. **Testing** — builds an acceptance checklist (does the port match, is the service account scoped correctly, etc.)
7. **HALT — human-apply gate** — a human reviews and runs `gcloud run services replace` themselves
8. **Deployment** — apply checklist + rollback notes prepared for that human step
9. **RunAudit** — whole-run QA once the human confirms apply
10. **Memory** — logs the run for the next session's cache

## Placeholder mapping used here

| Placeholder | Value in this example |
|---|---|
| `{{SYSTEM_NAME}}` | `CloudRunConfigGen` |
| `{{VERSION}}` | `1.0` |
| `{{ARTIFACT}}` | Cloud Run service YAML |
| `{{PLATFORM}}` | Google Cloud Run |
| `{{ENVIRONMENTS}}` | `dev, staging` |
| `{{PROD_ENV}}` | `prod` |
| `{{GENERATION_METHOD}}` | `gcloud run services describe --format=export` |
| `{{LIVE_MODE}}` / `{{OFFLINE_MODE}}` | `live` / `offline` |
| `{{STANDALONE_TRIGGER}}` | `one-off quota/limits lookup for a Cloud Run service` |
| `{{STANDALONE_AUTH}}` | `GCP_QUOTA_API_TOKEN env var` |

See [framework.config.json](framework.config.json) for the config used to generate `.github/` and `AGENTS.md` via `scripts/init_framework.py`.

The standalone tool in this example handles a one-off quota/limits lookup — a task with its own auth (`GCP_QUOTA_API_TOKEN`) that's unrelated to the config-generation pipeline, demonstrating the isolation pattern.

## Try it

Point GitHub Copilot Chat (or any `.agent.md`-compatible runner) at this folder's `.github/agents/Orchestrator.agent.md` and ask:

> "Generate the Cloud Run config for the `checkout-api` service in staging."

It will run the delivery-first chain and stop at the human-apply gate — nothing reaches `prod` without you running the apply command yourself.
