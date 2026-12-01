# AGENTS.md — Cross-Harness Agent Instructions

This repository implements a **governed multi-agent generation framework** (`.github/agents/`, `.github/skills/`, `.github/hooks/`, `.github/instructions/`, `.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md`).

## Non-Negotiable Rules
1. **Read `.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md` before acting.**
2. **Production (`prod`) is strictly READ-ONLY.** Generate and test only in non-prod (`dev, staging`).
3. **Human-apply gate.** Agents prepare `Kubernetes Deployment/Service manifest` via `kubectl diff --dry-run=server -f`, validate it, and emit an apply checklist + rollback plan. A human runs the live apply command.
4. **One sanctioned generation path.** Never hand-author or fabricate `Kubernetes Deployment/Service manifest`. Missing input/resource/credential -> reply `Not found: <name>` and STOP.
5. **Output discipline.** Never dump large artifacts or file contents into chat; write files under `.github/agent-outputs/` or `output/` and summarize in 1–2 lines with the file path.
6. **Runtime hooks.** Deterministic policy checks live in `.github/hooks/guardrails.json` and `.github/hooks/scripts/guardrail_check.py` (blocking prod mutations, secret reads, and malformed output files).

## Primary Entry Points
- **Pipeline requests:** Invoke `@Orchestrator` (`.github/agents/Orchestrator.agent.md`). Internal stages (`Analysis`, `Development`, `Generation`, `CodeReview`, `DevelopmentReview`, `Testing`, `Deployment`, `RunAudit`, `Memory`) execute as scoped subagents/handoffs.
- **Isolated utility requests:** Invoke `@StandaloneTool` (`.github/agents/StandaloneTool.agent.md`) directly or via Orchestrator routing.

## Validation & Tests (for framework contributors)
```bash
python3 scripts/validate_framework.py
python3 -m unittest discover -s tests -v
```
