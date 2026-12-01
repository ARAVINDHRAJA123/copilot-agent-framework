---
name: Agent Skills Authoring
description: Authoring rules for modular Agent Skills under .github/skills/
applyTo: ".github/skills/**"
---
# Agent Skill Authoring Rules

- Follow the open `agentskills.io` structure: `.github/skills/<skill-name>/SKILL.md` with YAML `name` matching `<skill-name>` and a crisp, trigger-focused `description`.
- Keep `SKILL.md` focused and concise so progressive disclosure only loads relevant domain playbooks when triggered.
- Never duplicate or contradict `.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md`.
