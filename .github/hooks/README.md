# Runtime Guardrail Hooks (Multi-IDE)

`guardrail_check.py` enforces non-negotiable Operating Contract rules deterministically outside the LLM prompt across **VS Code GitHub Copilot, GitHub Copilot CLI, Claude Code, and Cursor**:

- **Production safety (#1) & Human-apply gate (#3):** Blocks live apply/deploy/delete mutations (`kubectl apply/delete`, `gcloud run deploy/replace`, `terraform apply/destroy`, `helm install/upgrade`, force-pushes, and prod-targeted infra mutations) while allowing explicit read-only commands and single-segment `--dry-run=server`/`--dry-run=client` checks.
- **Secrets protection (#11):** Blocks reading `.env` / `.env.*` (except `.env.example`, `.env.sample`, `.env.template`), `*.pem`/`*.key` files, credential JSON files, and printing or dumping secret environment variables (`echo $API_KEY`, `printenv`, `env`).
- **Output formatting (#6):** Warns on post-edit hooks if a file under `.github/agent-outputs/*.md` begins with `---` instead of a `#` heading.

## Supported Harnesses (Auto-Detected)

| Harness | Config File | Events Wired | Allow / Deny Response |
|---|---|---|---|
| **VS Code Copilot** (default) | `.github/hooks/guardrails.json` | `PreToolUse`, `PostToolUse` | `{}` (exit `0`) / `hookSpecificOutput.permissionDecision: "deny"` (exit `2`) |
| **GitHub Copilot CLI** | Opt-in camelCase schema below | `preToolUse`, `postToolUse` | `{}` (exit `0`) / `permissionDecision: "deny"` (exit `2`) |
| **Claude Code** (`--targets claude`) | `.claude/settings.json` | `PreToolUse`, `PostToolUse` (`${CLAUDE_PROJECT_DIR}`) | `{}` (exit `0`) / `hookSpecificOutput` + stderr (exit `2`) |
| **Cursor IDE & CLI** (`--targets cursor`) | `.cursor/hooks.json` (`version: 1`, `failClosed: true`) | `preToolUse`, `beforeTabFileRead`, `postToolUse` (also normalizes `beforeShellExecution`, `beforeReadFile`, `afterFileEdit`) | `{"permission": "allow"}` (exit `0`) / `{"permission": "deny", "user_message", "agent_message"}` (exit `2`) |

> **Avoid double-firing hooks:** Cursor can optionally load third-party Claude Code hooks. Only generate the `--targets` your team actually uses in a repository (e.g. `--targets copilot,claude` or `--targets copilot,cursor`).

## GitHub Copilot CLI (Opt-In Schema)

To avoid VS Code auto-discovering a second `.json` file in `.github/hooks/` and firing hooks twice, keep only `guardrails.json` in `.github/hooks/`. If you run exclusively in GitHub Copilot CLI, use the camelCase schema:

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

Edit `policy.json` (or let `scripts/init_framework.py` populate it from `PROD_ENV`) to add environment-specific production identifiers (e.g. `prd-cluster`, `acme_prod`) and any extra protected secret filenames. `guardrail_check.py` resolves `policy.json` from `cwd`, `workspace_roots`, `CLAUDE_PROJECT_DIR`, `CURSOR_PROJECT_DIR`, or alongside the script itself.
