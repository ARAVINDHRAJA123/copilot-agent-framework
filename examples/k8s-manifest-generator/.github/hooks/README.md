# Runtime Guardrail Hooks (Multi-IDE)

`guardrail_check.py` enforces non-negotiable Operating Contract rules deterministically outside the LLM prompt across **VS Code GitHub Copilot, GitHub Copilot CLI, Claude Code, and Cursor**:

- **Production safety (#1) & Human-apply gate (#3):** Blocks live apply/deploy/delete mutations (`kubectl apply/delete`, `gcloud run deploy/replace`, `terraform apply/destroy`, `helm install/upgrade`, force-pushes, remote branch deletions via `git push`, and prod-targeted infra mutations) while allowing explicit read-only commands and single-segment `--dry-run=server`/`--dry-run=client` checks.
- **Secrets protection (#11):** Blocks reading `.env` / `.env.*` (except `.env.example`, `.env.sample`, `.env.template`), `*.pem`/`*.key`/`*.p12`/`*.pfx`/`*.ppk` files, SSH private keys (`id_rsa`, `id_ed25519`, …; `.pub` files stay readable), credential JSON files, and printing or dumping secret environment variables (`echo $API_KEY`, `printenv`, `env`).
- **Output formatting (#6):** Warns on post-edit hooks if a file under `.github/agent-outputs/*.md` begins with `---` instead of a `#` heading.

## Supported Harnesses (Auto-Detected)

| Harness | Config File | Events Wired | Allow / Deny Response |
|---|---|---|---|
| **VS Code Copilot** (default) | `.github/hooks/guardrails.json` | `PreToolUse`, `PostToolUse` | `{}` (exit `0`) / `hookSpecificOutput.permissionDecision: "deny"` (exit `2`) |
| **GitHub Copilot CLI** | `.github/hooks/guardrails.json` (same file; folder must be trusted, see below) | `PreToolUse`, `PostToolUse` (Copilot accepts PascalCase as aliases) | `{}` (exit `0`) / top-level `permissionDecision: "deny"` + `permissionDecisionReason` (exit `0`: Copilot CLI ignores stdout on exit `2` and would show only "hook exited with code 2") |
| **Claude Code** (`--targets claude`) | `.claude/settings.json` | `PreToolUse`, `PostToolUse` (`${CLAUDE_PROJECT_DIR}`) | `{}` (exit `0`) / `hookSpecificOutput` + stderr (exit `2`) |
| **Cursor IDE & CLI** (`--targets cursor`) | `.cursor/hooks.json` (`version: 1`, `failClosed: true`) | `preToolUse`, `beforeTabFileRead`, `postToolUse` (also normalizes `beforeShellExecution`, `beforeReadFile`, `afterFileEdit`) | `{"permission": "allow"}` (exit `0`) / `{"permission": "deny", "user_message", "agent_message"}` (exit `2`) |

> **Avoid double-firing hooks:** Cursor can optionally load third-party Claude Code hooks. Only generate the `--targets` your team actually uses in a repository (e.g. `--targets copilot,claude` or `--targets copilot,cursor`).

## GitHub Copilot CLI

`guardrails.json` works in Copilot CLI as is: it uses Copilot's documented shape (`version: 1`, `bash`/`powershell`, `timeoutSec`), and Copilot accepts the PascalCase event names as aliases that send the same snake_case payload VS Code and Claude Code use. Keep a single hook file in `.github/hooks/` so VS Code doesn't fire the guardrail twice.

**Trust the folder first.** Copilot CLI skips repository hooks in folders you haven't trusted and prints `Skipped repository hooks (.github/hooks) because the folder … is not trusted`. Approve the folder when Copilot asks, or add it to `trustedFolders` in `~/.copilot/config.json`. (`COPILOT_ALLOW_ALL=true` also trusts it, but approves every tool.)

**Deny responses.** Copilot CLI drops a hook's stdout when it exits `2`, so `guardrail_check.py` recognizes Copilot CLI payloads (no `transcript_path`) and denies with exit `0` plus a top-level `permissionDecision: "deny"` and `permissionDecisionReason`, which Copilot shows. Claude Code and VS Code still get exit `2`; a misdetection still blocks in every harness.

## Customizing Policy

Edit `policy.json` (or let `scripts/init_framework.py` populate it from `PROD_ENV`) to add environment-specific production identifiers (e.g. `prd-cluster`, `acme_prod`) and any extra protected secret filenames. `guardrail_check.py` resolves `policy.json` from `cwd`, `workspace_roots`, `CLAUDE_PROJECT_DIR`, `CURSOR_PROJECT_DIR`, or alongside the script itself.
