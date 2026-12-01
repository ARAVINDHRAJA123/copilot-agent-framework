---
name: adapt-framework
description: Adapt the copilot-agent-framework template to a concrete platform, environment set, and generation method, then validate zero leftover placeholders.
---
# Adapt Framework Skill

Use this playbook when bootstrapping a new project from `copilot-agent-framework`.

## Steps
1. Collect the target system values:
   - `SYSTEM_NAME`, `VERSION`, `ARTIFACT`, `PLATFORM`, `ENVIRONMENTS`, `PROD_ENV`, `GENERATION_METHOD`, `LIVE_MODE`, `OFFLINE_MODE`, `STANDALONE_TRIGGER`, `STANDALONE_AUTH`
   - Optional archetype selections (`Research`, `Conversational`, `Ingestion`, `Monitoring`, `Triage`, `Reporting`) and their placeholders if kept.
2. Create a JSON config file (see `examples/config-generator/framework.config.json`) or pass CLI flags to `scripts/init_framework.py`:
   ```bash
   python3 scripts/init_framework.py --config path/to/framework.config.json --dest /path/to/target-repo
   ```
3. Run the validator on the generated output:
   ```bash
   python3 scripts/validate_framework.py /path/to/target-repo
   ```
4. Customize `.github/hooks/policy.json` with your exact `PROD_ENV` identifiers and protected file patterns so `guardrail_check.py` blocks production writes deterministically.
5. Never weaken any of the 12 Operating Contract guardrails.
