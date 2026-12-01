# Contributing

## Adding or editing a role archetype

1. Clone the closest `.agent.md` template in `.github/agents/`.
2. Keep valid YAML frontmatter using standard VS Code / GitHub Copilot properties only (`name`, `description`, `tools`, `user-invocable`, optional `agents`, `handoffs`, `model`, `disable-model-invocation`, `target`, `mcp-servers`, `hooks`). Do not use unsupported properties such as `tags`.
3. Enforce least-privilege `tools` (read-only and review agents must never declare `execute`) and preserve the line 1 version banner.
4. Register any new pipeline agent in `Orchestrator.agent.md`'s `agents:` list and `Managed agents`. If it is a standalone utility, follow `StandaloneTool.agent.md` isolation instead.
5. Confirm it does not weaken any rule in `.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md` or `.github/hooks/scripts/guardrail_check.py`.
6. Use POSIX paths (`output/`, `.github/agent-outputs/`) everywhere.

## Updating worked examples

Update the scenario's `framework.config.json` and regenerate cleanly:
```bash
python3 scripts/init_framework.py --config examples/config-generator/framework.config.json --dest examples/config-generator
python3 scripts/init_framework.py --config examples/k8s-manifest-generator/framework.config.json --dest examples/k8s-manifest-generator
```

## Validation before opening a PR

```bash
python3 scripts/validate_framework.py
python3 -m unittest discover -s tests -v
```
