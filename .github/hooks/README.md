# Runtime Guardrail Hooks

`.github/hooks/scripts/guardrail_check.py` enforces non-negotiable Operating Contract rules deterministically outside the LLM prompt:

- **Production safety (#1) & Human-apply gate (#3):** Blocks live apply/deploy/delete mutations (`kubectl apply/delete`, `gcloud run deploy/replace`, `terraform apply/destroy`, `helm install/upgrade`, force-pushes, and prod-targeted infra mutations) while allowing explicit read-only commands and single-segment `--dry-run=server`/`--dry-run=client` checks.
- **Secrets protection (#11):** Blocks reading `.env` / `.env.*` (except `.env.example`, `.env.sample`, `.env.template`), `*.pem`/`*.key` files, credential JSON files, and printing or dumping secret environment variables (`echo $API_KEY`, `printenv`, `env`).
- **Output formatting (#6):** Warns via `PostToolUse` if a file under `.github/agent-outputs/*.md` begins with `---` instead of a `#` heading.

## VS Code (Active Default)

VS Code auto-loads `.github/hooks/guardrails.json`, which uses the `PreToolUse` / `PostToolUse` event schema.

## GitHub Copilot CLI (Opt-In Schema)

`guardrail_check.py` already accepts both VS Code (`hook_event_name`, `tool_name`, `tool_input`) and Copilot CLI (`hookEventName`, `toolName`, `toolArgs`) JSON payloads.

To avoid VS Code auto-discovering a second `.json` file and firing hooks twice, keep only `guardrails.json` in `.github/hooks/`. If you run exclusively in GitHub Copilot CLI, replace `guardrails.json` (or place in your Copilot CLI hooks config) with the camelCase schema:

```json
{
  "version": 1,
  "hooks": {
    "preToolUse": [
      {
        "type": "command",
        "bash": "python3 .github/hooks/scripts/guardrail_check.py",
        "powershell": "python .github\\hooks\\scripts\\guardrail_check.py",
        "timeoutSec": 10
      }
    ],
    "postToolUse": [
      {
        "type": "command",
        "bash": "python3 .github/hooks/scripts/guardrail_check.py",
        "powershell": "python .github\\hooks\\scripts\\guardrail_check.py",
        "timeoutSec": 10
      }
    ]
  }
}
```

## Customizing Policy

Edit `.github/hooks/policy.json` (or let `scripts/init_framework.py` populate it from `PROD_ENV`) to add environment-specific production identifiers (e.g. `prd-cluster`, `acme_prod`) and any extra protected secret filenames.
