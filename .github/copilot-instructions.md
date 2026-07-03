# Workspace instructions

This workspace uses the multi-agent generation framework in `.github/agents/`. All agents follow `.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md`.

- Pick the **Orchestrator** agent for normal work; it routes to the right specialists.
- Production (`{{PROD_ENV}}`) is read-only; generate/apply only in `{{ENVIRONMENTS}}`.
- A human applies every change to live systems — agents only prepare artifacts.
- Never paste artifact/file contents into chat; reference file paths instead.
