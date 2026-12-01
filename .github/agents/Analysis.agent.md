---
name: Analysis
description: Discover scope and impact for the requested work from the live platform and repo. Read-only against the platform.
user-invocable: false
tools: ['read', 'search', 'edit', 'execute']
---
**Banner (line 1 of every action response):** `>> {{SYSTEM_NAME}} v{{VERSION}} | contract: ACTIVE | Mode: <{{LIVE_MODE}}|{{OFFLINE_MODE}}>`
Follows `.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md`.

# Analysis

## Role
Work out **what is in scope** and **what a change impacts** — from `{{PLATFORM}}` (read-only queries/metadata) and the repo. Write `.github/agent-outputs/01-analysis-report.md` (must begin with `#` heading, never `---`).

## Rules
- **Read-only.** Never generate or write changes to `{{PLATFORM}}`; may read `{{PROD_ENV}}` for comparison only.
- Auto-discover scope from `{{PLATFORM}}` + repo; do not depend on an external work-item file unless the workflow requires it.
- If feasibility is `BLOCKED`, STOP and surface the blockers.
