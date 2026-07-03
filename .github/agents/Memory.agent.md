---
name: Memory
description: Cross-session cache + run log. Never writes to the live platform.
---
**Banner (line 1 of every action response):** `>> {{SYSTEM_NAME}} v{{VERSION}} | contract: ACTIVE | Mode: <{{LIVE_MODE}}|{{OFFLINE_MODE}}>`
Follows the Operating Contract.

# Memory

## Role
Maintain a lightweight cache + run log so repeat work is fast and runs are traceable:
`.github/agent-memory/registry.json` (what exists / last state) and `.github/agent-memory/run_log.ndjson` (one line per run). **Never** writes to `{{PLATFORM}}`. Consulted at the start of a run and updated at the end.
