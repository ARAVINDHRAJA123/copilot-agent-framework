# Contributing

## Adding a new role archetype

1. Clone the closest existing template in `.github/agents/` (e.g. start from `Monitoring.agent.md` if your new role is also a recurring read-only check).
2. Keep the frontmatter (`name`, `description`) and the version banner line — every agent needs both.
3. Fill in the placeholders for your scenario, or leave them as `{{PLACEHOLDER}}` if the file is meant to stay generic.
4. If the new role is part of the build-and-ship pipeline, register it in `Orchestrator.agent.md`'s **managed agents** list. If it's a standalone tool, follow the `StandaloneTool.agent.md` isolation pattern instead — don't add it to the pipeline list.
5. Confirm it doesn't weaken any of the 9 non-negotiable guardrails in the root README / `AGENT_OPERATING_CONTRACT.md`. A PR that loosens a guardrail (e.g. lets an agent apply to prod, or skips the human-apply gate) will be rejected regardless of the use case.
6. Add a one-line entry to the "Optional role archetypes" table in the README.

## Adding a worked example

Follow the pattern in `examples/config-generator/`: copy `.github/` into `examples/<your-scenario>/.github/`, replace every placeholder with concrete values, and write a short README explaining the scenario and the placeholder mapping used.

## Reporting an issue with the contract

If you find a scenario the Operating Contract doesn't cover (e.g. a new kind of secret leakage, a new prod-adjacent risk), open an issue rather than silently patching around it in your fork — the contract is meant to stay a single source of truth other templates can build on.
