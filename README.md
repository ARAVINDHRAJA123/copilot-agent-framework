# Multi-Agent Generation Framework — Template (v3.0)

[![CI](https://github.com/ARAVINDHRAJA123/copilot-agent-framework/actions/workflows/ci.yml/badge.svg)](https://github.com/ARAVINDHRAJA123/copilot-agent-framework/actions/workflows/ci.yml)

A reusable, **project-agnostic, multi-IDE** multi-agent governance framework compiling from **one canonical source of truth** to **VS Code GitHub Copilot, Claude Code, Cursor, and OpenAI Codex**. It **generates an artifact via one sanctioned path, reviews it, tests it, and prepares deployment — while a human applies every live change** and a **universal deterministic runtime hook engine** enforces safety outside the LLM prompt.

---

## What's inside

- **Cross-harness entry points:** `AGENTS.md` (universal) + `.github/copilot-instructions.md` + path-scoped `.github/instructions/*.instructions.md` (`applyTo:` globs).
- **Least-privilege custom agents (`.github/agents/*.agent.md`):**
  - `Orchestrator` (`user-invocable: true`, `tools: ['read', 'search', 'agent']`, closed `agents:` allowlist, native `handoffs`).
  - 9 internal pipeline subagents (`user-invocable: false` so your agent picker stays uncluttered): `Analysis`, `Development`, `Generation`, `CodeReview`, `DevelopmentReview`, `Testing`, `Deployment`, `RunAudit`, `Memory`.
  - Isolated `StandaloneTool` (`user-invocable: true`, independent banner/auth) + 6 optional role archetypes.
- **Deterministic runtime guardrails (`.github/hooks/`):** `PreToolUse` and `PostToolUse` hooks (`guardrail_check.py`) that fail closed (exit `2` + JSON `deny`) on production mutations, live apply commands (`kubectl apply`, `gcloud run deploy/replace`, `terraform apply`), force-pushes, or `.env`/key file reads — rather than relying on prompt rules alone.
- **On-demand Agent Skills (`.github/skills/*/SKILL.md`):** `agentskills.io`-compliant progressive-disclosure playbooks (`adapt-framework`, `human-apply-gate`, `run-audit-rubric`).
- **Scaffolder, validator & CI:** Zero-dependency Python tooling (`scripts/init_framework.py`, `scripts/validate_framework.py`, `tests/test_framework.py`) + `.github/workflows/copilot-setup-steps.yml` and `.github/workflows/ci.yml`.

---

## Folder layout

```text
.
├── AGENTS.md                                  # Universal cross-harness agent instructions
├── .github/
│   ├── copilot-instructions.md                # Workspace-wide Copilot instructions
│   ├── instructions/                          # Path-scoped rules (`applyTo:` globs)
│   │   ├── agent-definitions.instructions.md
│   │   ├── agent-outputs.instructions.md
│   │   └── skills.instructions.md
│   ├── agents/                                # 11 core pipeline/standalone + 6 optional archetypes
│   ├── skills/                                # On-demand SKILL.md playbooks (agentskills.io)
│   │   ├── adapt-framework/SKILL.md
│   │   ├── human-apply-gate/SKILL.md
│   │   └── run-audit-rubric/SKILL.md
│   ├── hooks/                                 # Deterministic runtime safety hooks
│   │   ├── README.md                          # VS Code & Copilot CLI hook schema guide
│   │   ├── guardrails.json
│   │   ├── policy.json
│   │   └── scripts/guardrail_check.py
│   ├── knowledge-layer/
│   │   └── AGENT_OPERATING_CONTRACT.md        # Single source of truth (12 rules)
│   ├── workflows/
│   │   ├── ci.yml                             # Validates template + worked examples + hook tests
│   │   └── copilot-setup-steps.yml            # GitHub Copilot coding agent environment setup
│   ├── agent-outputs/                         # Gitignored per-run reports (01..05)
│   └── agent-memory/                          # Gitignored cross-session cache/run log
├── scripts/
│   ├── init_framework.py                      # Adapts placeholders & copies selected agents/skills
│   └── validate_framework.py                  # Audits schemas, tools, cross-refs, and placeholders
├── tests/
│   └── test_framework.py                      # Unittest suite for validator, scaffolder & hooks
├── examples/
│   ├── config-generator/                      # Worked example: Google Cloud Run service YAML
│   └── k8s-manifest-generator/                # Worked example: GKE Kubernetes Deployment/Service
└── output/                                    # Gitignored generated artifacts + run-summaries/
```

---

## Least-privilege agent roster

| Agent | `user-invocable` | Allowed `tools` | Role |
|---|---|---|---|
| `Orchestrator` | `true` | `read`, `search`, `agent` | Routes requests to `agents:` allowlist; enforces delivery-first gates |
| `Analysis` | `false` | `read`, `search`, `edit`, `execute` | Read-only scope/impact discovery (`01-analysis-report.md`) |
| `Development` | `false` | `read`, `search`, `edit` | Implementation plan (`02-development-changes.md`) |
| `Generation` | `false` | `read`, `search`, `edit`, `execute` | **Only** generator via `{{GENERATION_METHOD}}` (`output/`) + handoff to `CodeReview` |
| `CodeReview` | `false` | `read`, `search`, `edit` | Fast pre-delivery CRITICAL safety & correctness check (`03-code-review-feedback.md`) |
| `DevelopmentReview` | `false` | `read`, `search`, `edit` | Post-delivery conformance gate (`02b-development-review.md`) |
| `Testing` | `false` | `read`, `search`, `edit`, `execute` | Acceptance checks & dry-run verification (`04-testing-strategy.md`) |
| `Deployment` | `false` | `read`, `search`, `edit` | Apply checklist + rollback (`05-deployment.md`) + human-confirmed handoff to `RunAudit` |
| `RunAudit` | `false` | `read`, `search`, `edit` | Whole-run evidence QA (`output/run-summaries/run_audit_<ts>.md`) |
| `Memory` | `false` | `read`, `search`, `edit` | Lightweight `.github/agent-memory/` registry + NDJSON run log |
| `StandaloneTool` | `true` | `read`, `search`, `edit`, `execute` | Isolated utility script runner (own version banner & env-var auth) |

**Optional archetypes (`user-invocable: true`):** `Research` (`read`, `search`, `edit`), `Conversational` (`read`, `search`), `Ingestion` (`read`, `search`, `edit`, `execute`), `Monitoring` (`read`, `search`, `edit`, `execute`), `Triage` (`read`, `search`, `edit`), `Reporting` (`read`, `search`, `edit`).

---

## Quick start: adapt to your project in one command

1. Create a `framework.config.json` (see [examples/config-generator/framework.config.json](examples/config-generator/framework.config.json)) and run (non-destructive by default — preserves existing `.github/` workflows, `CODEOWNERS`, `.claude/settings.json` user settings, and `.cursor/hooks.json` entries; pass `--clean` to reset target folders):
   ```bash
   # Default (VS Code GitHub Copilot)
   python3 scripts/init_framework.py \
     --config examples/config-generator/framework.config.json \
     --dest /path/to/your-repo

   # Multi-IDE (any combination of: copilot, claude, cursor, codex, or all)
   python3 scripts/init_framework.py \
     --config examples/config-generator/framework.config.json \
     --dest /path/to/your-repo \
     --targets copilot,claude,cursor,codex
   ```
   Optional `framework.config.json` blocks:
   - `"targets"`: list of IDE targets to emit (`["copilot"]` by default; supports `copilot`, `claude`, `cursor`, `codex`, `all`). Only emit the targets your team actually uses so IDEs that cross-read folders (e.g., Cursor reading `.claude/`) don't double-load rules or hooks.
   - `"tools_overrides"`: replace default tool allowlists per agent (e.g., `{"Analysis": ["read", "search", "edit", "mcp:bq-mcp"]}` to remove shell `execute` when a read-only MCP server is available).
   - `"model_tiers"`: opt-in per-agent `model:` frontmatter pins (e.g., fast model for `CodeReview`/`Triage`, reasoning model for `Orchestrator`/`Development`). Omitted by default so agents inherit your active model picker.
2. Or validate an existing adapted repo at any time:
   ```bash
   python3 scripts/validate_framework.py /path/to/your-repo
   ```
3. Run the full framework test suite:
   ```bash
   python3 -m unittest discover -s tests -v
   ```

### Multi-IDE target matrix

| Target (`--targets`) | Root Instructions | Scoped Rules | Custom Subagents | Skills (`SKILL.md`) | Runtime Hooks |
|---|---|---|---|---|---|
| `copilot` (default) | `AGENTS.md` + `.github/copilot-instructions.md` | `.github/instructions/*.instructions.md` | `.github/agents/*.agent.md` | `.github/skills/` | `.github/hooks/guardrails.json` |
| `claude` | `AGENTS.md` + `CLAUDE.md` | `.claude/rules/*.md` (`paths:`) | `.claude/agents/*.md` (`tools`, `disallowedTools`, `skills`) | `.claude/skills/` | `.claude/settings.json` (merged) |
| `cursor` | `AGENTS.md` + `.cursor/rules/operating-contract.mdc` | `.cursor/rules/*.mdc` (`globs:`) | `.cursor/agents/*.md` (`readonly: true` on non-writing agents) | `.cursor/skills/` | `.cursor/hooks.json` (`version: 1`, `failClosed: true`, merged) |
| `codex` | `AGENTS.md` (Codex reads up to 32 KiB across all AGENTS.md files) | — | `AGENTS.md` triggers | `.agents/skills/` | — |

### Placeholder reference
| Placeholder | Used by | Example |
|---|---|---|
| `{{SYSTEM_NAME}}` | Core pipeline | `CloudRunConfigGen` |
| `{{VERSION}}` | Core pipeline | `1.0` |
| `{{ARTIFACT}}` | Core pipeline | `Cloud Run service YAML` |
| `{{PLATFORM}}` | Core pipeline | `Google Cloud Run` |
| `{{ENVIRONMENTS}}` | Core pipeline | `dev, staging` |
| `{{PROD_ENV}}` | Core pipeline + hook policy | `prod` |
| `{{GENERATION_METHOD}}` | `Generation` + Contract | `gcloud run services describe --format=export` |
| `{{LIVE_MODE}}` / `{{OFFLINE_MODE}}` | All agents | `live` / `offline` |
| `{{STANDALONE_TRIGGER}}` | `Orchestrator` + `StandaloneTool` | `one-off quota/limits lookup` |
| `{{STANDALONE_AUTH}}` | `StandaloneTool` | `GCP_QUOTA_API_TOKEN env var` |
| Optional archetype tokens | Keep only archetypes you use | `{{SOURCES}}`, `{{KNOWLEDGE_BASE}}`, `{{SOURCE}}`, `{{STAGING}}`, `{{TARGET}}`, `{{CHECKS}}`, `{{TAXONOMY}}`, `{{ROUTES}}`, `{{REPORT_TYPE}}` |

---

## Worked examples

Both worked examples are generated and CI-validated from `framework.config.json` with zero unresolved placeholders:
- **[examples/config-generator/](examples/config-generator/)** — Google Cloud Run service YAML configs (`gcloud run services describe --format=export`).
- **[examples/k8s-manifest-generator/](examples/k8s-manifest-generator/)** — GKE Kubernetes Deployment/Service manifests (`kustomize build overlays/<env>` + `kubectl diff --dry-run=server`).

---

## Non-negotiable guardrails (enforced by contract + runtime hooks)

1. **Production is read-only to agents** (`PreToolUse` hook + Contract #1).
2. **Human-apply gate** — agents prepare artifacts, checklists, and rollback notes; `PreToolUse` blocks live apply commands (`gcloud run deploy/replace`, `kubectl apply`, `terraform apply`); humans apply and confirm (#3).
3. **One sanctioned generation path** — produce `{{ARTIFACT}}` only via `{{GENERATION_METHOD}}` (#2).
4. **No hallucination** — missing input/resource/credential → `Not found: <name>` and STOP (#4).
5. **Source of truth = version control** (#5).
6. **Output discipline** — 1–2 line summary + file path under `output/` or `.github/agent-outputs/` (#6).
7. **Version banner + mode on line 1** of every action response (#7).
8. **Delivery-first, separated review** across `CodeReview`, `DevelopmentReview`, and `RunAudit` (#8, #9).
9. **Secrets via environment variables** — `PreToolUse` blocks reading `.env`, `*.pem`, `*.key`, `token.json`, `client_secret.json`, or echoing secret env vars (#11).

See [.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md](.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md) for all 12 rules.
