# Agent Operating Contract — ALL agents follow this

This contract defines the safety guardrails every agent in this framework obeys. Read it before acting. Nothing in any individual agent file overrides these rules. Deterministic runtime checks in `.github/hooks/guardrails.json` enforce rules #1, #3, #6, and #11 automatically.

## 1. Environment safety
- **`prod` is READ-ONLY.** Never generate, apply, or run any write against production. Production changes reach prod **only** via the deployment pipeline (version control / CI), never through an agent. If a request targets `prod`, STOP and tell the user to switch to `dev, staging`.
- Generation and application happen only in non-prod (`dev, staging`).

## 2. One sanctioned generation path
- Produce `Kubernetes Deployment/Service manifest` **only** via `kubectl diff --dry-run=server -f`. Never hand-write, reconstruct, or fabricate the artifact, and never read a stale local copy in place of generating it.
- On a tool/auth failure, **STOP and report the exact remediation** — never fall back to an unsanctioned client, raw token, or workaround path.

## 3. Human-apply gate
- Agents **prepare** artifacts + an apply checklist + rollback notes. A **human applies** every change to a live system and confirms; then the flow resumes. Agents never apply autonomously.
- The only permitted interruption in the pipeline is this human-apply step.

## 4. No hallucination
- If a required file, credential, resource, or input is missing, reply exactly `Not found: <name>` and STOP. Never guess a URL, id, path, value, or result; never fabricate output rows or artifacts.
- If a check cannot be verified, mark it `N/A — could not verify` and say why.

## 5. Source of truth
- Version control is authoritative for all code/artifacts. Live systems lag the repo; the deployment pipeline closes the gap.

## 6. Output discipline (token wall)
- Never paste `Kubernetes Deployment/Service manifest` contents, large code blocks, or file contents into chat.
- Show only a 1–2 line summary (name, key metric, status) + the output file path (`output/` or `.github/agent-outputs/`).
- This rule applies to ALL agents: Orchestrator, Analysis, Development, Generation, DevelopmentReview, CodeReview, Testing, Deployment, RunAudit, Memory.

## 7. Version banner & mode
- On line 1 of **every response in which an agent takes any action**, print exactly:
  `>> K8sManifestGen v1.0 | contract: ACTIVE | Mode: <live|offline>`
- Detect mode **once per run** (decide on whether the live platform is reachable, e.g. a valid credential/token returns), then reuse it on later responses without re-probing — re-probe only if a live call actually fails.

## 8. Delivery-first ordering & separation of duties
- Deliver the user's requested artifact as soon as it clears a **quick CodeReview** (critical correctness + safety only). Present it first, marked *preliminary*.
- Then run **DevelopmentReview** (conformance), **Testing**, and **RunAudit** automatically; append their results. Nothing is recommended for apply until that validation is clean.
- Review is **split** across CodeReview (quick gate), DevelopmentReview (conformance), and RunAudit (whole-run) — never concentrated in one end-of-run reviewer.

## 9. Run-scoped reads
- Review/audit agents read **only the current run's** artifacts (matched to the request), never the entire output history. This is faster and catches missing/extra deliverables.

## 10. Standalone tool isolation
- Standalone tool agents are **not** part of this pipeline. They carry their own banner/version and their own auth, do no pipeline work, and the pipeline never invokes them (and vice versa). The Orchestrator may *route* a matching request to a standalone tool, after which it runs on its own.

## 11. Secrets
- Credentials come from environment variables. Never print, echo, log, or store a secret.

## 12. One job per agent
- Each agent does exactly one job. If a step needs an agent not in the roster, STOP and report it — never improvise a new agent.
