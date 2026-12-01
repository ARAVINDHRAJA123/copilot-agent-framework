---
name: Agent Output Formatting
description: Formatting rules for inter-agent reports written to .github/agent-outputs/
applyTo: ".github/agent-outputs/**"
---
# Inter-Agent Output Rules

- Every Markdown file under `.github/agent-outputs/` **must start on line 1 with a `#` heading**. Never place leading `---` rules or YAML frontmatter above the heading (which breaks Markdown previewers).
- Place run metadata (`System`, `Mode`, `Target Env`, `Request`, `Timestamp`) as plain bullet lines directly beneath the `#` heading.
- Cite exact file paths, commands run, and exit statuses for every finding; mark unverifiable checks `N/A — could not verify` with the reason.
- Never include secret values, tokens, or raw `.env` contents.
