---
name: Agent Definitions Guardrails
description: Standards for editing custom agents under .github/agents/*.agent.md
applyTo: ".github/agents/**/*.agent.md"
---
# Custom Agent Authoring Rules

- Keep valid YAML frontmatter with `name` and `description` (and standard VS Code / Copilot keys only: `tools`, `agents`, `handoffs`, `model`, `user-invocable`, `disable-model-invocation`, `target`, `mcp-servers`, `hooks`). Do not use unsupported frontmatter keys such as `tags`.
- Enforce **least-privilege `tools`**: read-only and review agents must never declare `execute`; only `Orchestrator` declares `agent` and `agents: [...]`.
- Set `user-invocable: false` on internal pipeline stages so the user picker surfaces entry points (`Orchestrator`, `StandaloneTool`, and standalone archetypes).
- Preserve line 1 banner instruction (`>> ... | contract: ACTIVE | Mode: ...`) and never weaken any of the 12 rules in `.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md`.
- Always use POSIX forward-slash paths (`output/`, `.github/agent-outputs/`) — never Windows backslashes (`output\`).
