# Multi-Agent Generation Framework — Template

A reusable, **project-agnostic** template for an agent team (in VS Code GitHub Copilot Chat, or any agent runner that reads `.agent.md` files) that **generates an artifact, reviews it, tests it, and prepares deployment — while a human applies every change.** Adapt the placeholders to your platform and workflow.

## What you get
- A **pipeline** of specialist agents (generate → quick review → deliver → conformance → test → human apply → deploy → audit), coordinated by an Orchestrator.
- A **standalone tool agent** pattern (isolated from the pipeline, own version/auth).
- A central **Operating Contract** of safety guardrails every agent obeys.

## Folder layout
```
.github/
├── copilot-instructions.md                 # workspace-wide instructions (optional)
├── agents/
│   ├── Orchestrator.agent.md               # routes + enforces gates
│   ├── Analysis.agent.md                   # scope / impact discovery
│   ├── Development.agent.md                # implementation plan
│   ├── Generation.agent.md                 # produces the artifact (the only generator)
│   ├── DevelopmentReview.agent.md          # conformance: exactly what was asked?
│   ├── CodeReview.agent.md                 # quick correctness + safety gate
│   ├── Testing.agent.md                    # builds tests / acceptance checks
│   ├── Deployment.agent.md                 # apply checklist + rollback (human applies)
│   ├── RunAudit.agent.md                   # whole-run QA
│   ├── Memory.agent.md                     # cross-session cache + run log
│   └── StandaloneTool.agent.md             # isolated utility agent (own version/auth)
├── knowledge-layer/
│   └── AGENT_OPERATING_CONTRACT.md         # the guardrails — read first
└── agent-outputs/                          # per-run inter-agent outputs (created at runtime)
output/                                     # produced artifacts (created at runtime)
```

## Optional role archetypes (pick the ones that fit)
The 11 core files above are a **build-and-ship pipeline**. These 6 extra templates cover other shapes of work — clone the ones you need, delete the rest. All are generic and contract-compliant.

| Template | Use it for |
|---|---|
| `Research.agent.md` | Open-ended research / RAG — retrieve from sanctioned sources, synthesize an evidence-backed brief (read-only, cite-or-omit) |
| `Conversational.agent.md` | Q&A / support — answer from an approved knowledge base; escalate instead of guessing; no live actions without the human gate |
| `Ingestion.agent.md` | Data ingestion / ETL — extract + transform + land in staging; validate before load; promotion to prod is human-gated |
| `Monitoring.agent.md` | Monitoring / watchdog / alerting — recurring read-only checks that raise alerts + recommended actions; never auto-remediates |
| `Triage.agent.md` | Intake / triage / classification — label against a fixed taxonomy and route; low-confidence → human review |
| `Reporting.agent.md` | Reporting / summarization / docs — turn run outputs or retrieved data into a report; summarize only what's in the sources |

Adding any new role = clone the closest template, register it in the Orchestrator's managed list (if it's part of a flow), fill the placeholders, and it inherits the contract.

## Worked examples

Two fully adapted copies of this template, on deliberately different platforms — use them as a reference for what "adapt the template" looks like end to end:

- `examples/config-generator/` — generates Google Cloud Run service configs via `gcloud ... --format=export`
- `examples/k8s-manifest-generator/` — generates Kubernetes Deployment/Service manifests via `kubectl diff --dry-run=server`

Both fill in every placeholder and follow the same delivery-first chain, ending in a human-apply gate before anything reaches prod.

## How to adapt (find-and-replace the placeholders)
| Placeholder | Replace with |
|---|---|
| `{{SYSTEM_NAME}}` | your system's short name (used in the version banner) |
| `{{VERSION}}` | your version, e.g. `1.0` |
| `{{ARTIFACT}}` | what you generate (e.g. "view DDL", "config", "IaC plan") |
| `{{PLATFORM}}` | your target platform (e.g. a data warehouse, a cloud API) |
| `{{ENVIRONMENTS}}` | your non-prod tiers (e.g. `dev, test`) |
| `{{PROD_ENV}}` | your production environment identifier |
| `{{GENERATION_METHOD}}` | the ONE sanctioned way to produce the artifact (e.g. a stored procedure, a dry-run/plan command) |
| `{{LIVE_MODE}}` / `{{OFFLINE_MODE}}` | your two execution modes (e.g. `live` / `offline`) |

## Non-negotiable guardrails (preserved in every template — do not weaken)
1. **Production is read-only to agents.** Agents never generate or apply to `{{PROD_ENV}}`; prod changes reach production only via your deployment pipeline (version control), never through an agent.
2. **Human-apply gate.** Agents prepare artifacts and checklists; a human applies changes to live systems and confirms. Agents never apply autonomously.
3. **One sanctioned generation path.** Produce `{{ARTIFACT}}` only via `{{GENERATION_METHOD}}` — never hand-fabricate it, never switch tools to work around a failure.
4. **No hallucination.** Missing file/credential/resource → reply `Not found: <name>` and STOP. Never invent values, paths, or results.
5. **Source of truth = version control.** Whatever is committed is authoritative.
6. **Output discipline.** Never paste large artifact contents into chat; give a 1–2 line summary + the file path.
7. **Version banner + mode on line 1** of every action response.
8. **Delivery-first, separated review.** Deliver the requested artifact after a quick critical review; run conformance/tests/audit after; nothing is applied until validation is clean. Review work is split across agents (no single end-of-run reviewer).
9. **Secrets via environment variables** — never printed, echoed, or stored.

See `.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md` for the full contract.
