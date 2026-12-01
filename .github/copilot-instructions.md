# Workspace Instructions

This workspace uses the governed multi-agent generation framework defined in [AGENTS.md](../AGENTS.md) and [.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md](knowledge-layer/AGENT_OPERATING_CONTRACT.md).

- Route normal artifact requests through **Orchestrator** (`.github/agents/Orchestrator.agent.md`), which delegates to least-privilege subagents and enforces delivery-first gates.
- Production (`{{PROD_ENV}}`) is strictly read-only; generate/test only in `{{ENVIRONMENTS}}`.
- A human applies every change to live systems — agents only prepare artifacts, tests, and checklists.
- Never paste large artifact or file contents into chat; write them to `.github/agent-outputs/` or `output/` and cite file paths.
- Runtime guardrails in `.github/hooks/guardrails.json` enforce production-safety and secret-protection rules deterministically.
