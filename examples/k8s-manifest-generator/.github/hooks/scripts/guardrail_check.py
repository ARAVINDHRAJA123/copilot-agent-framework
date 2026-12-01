#!/usr/bin/env python3
"""Universal deterministic runtime guardrail hook for multi-IDE coding agents.

Enforces core Operating Contract invariants outside the LLM prompt:
- Rule #1 & #3: Block live apply/deploy/mutation commands (especially prod)
- Rule #11: Block secret file reads/prints or credential exfiltration
- Rule #6 / Agent Outputs: Warn when `.github/agent-outputs/*.md` starts with `---`

Supported harnesses (auto-detected from stdin JSON payload):
- VS Code GitHub Copilot (`PreToolUse`, `PostToolUse`, `tool_name`, `tool_input`)
- GitHub Copilot CLI (`preToolUse`, `postToolUse`, `toolName`, `toolArgs`)
- Claude Code (`PreToolUse`, `PostToolUse`, `tool_name`, `tool_input`, `CLAUDE_PROJECT_DIR`)
- Cursor IDE & CLI (`preToolUse`, `postToolUse`, `beforeShellExecution`, `beforeReadFile`,
  `beforeTabFileRead`, `afterFileEdit`, `cursor_version`, `workspace_roots`)

Fails closed (exit 2 + JSON deny + stderr reason) on policy violations.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_PROD_IDENTIFIERS = ("prod", "production")
DEFAULT_SECRET_FILES = (".env", "token.json", "client_secret.json", "credentials.json")

SHELL_TOOL_HINTS = (
    "bash",
    "sh",
    "zsh",
    "terminal",
    "run_command",
    "run_in_terminal",
    "shell",
    "powershell",
    "execute",
)

FILE_TOOL_HINTS = (
    "read",
    "view",
    "edit",
    "write",
    "create",
    "replace",
    "file",
)

CURSOR_PRE_EVENTS = {
    "beforeshellexecution",
    "beforereadfile",
    "beforetabfileread",
}

CURSOR_POST_EVENTS = {
    "afterfileedit",
    "aftertabfileedit",
}

# Mutating deployment / apply commands barred by Human-Apply Gate (#3)
MUTATING_APPLY_PATTERNS = (
    (
        re.compile(r"\bgcloud\s+run\s+(?:deploy|services\s+replace|services\s+delete|services\s+update)\b", re.I),
        "Human-apply gate (#3): agents prepare Cloud Run artifacts; humans run live deploy/replace commands.",
    ),
    (
        re.compile(r"\bkubectl\s+(?:apply|delete|patch|scale|rollout\s+undo|rollout\s+restart|replace|create)\b", re.I),
        "Human-apply gate (#3): agents may run read-only `kubectl diff --dry-run=server`; humans apply live cluster changes.",
    ),
    (
        re.compile(r"\bterraform\s+(?:apply|destroy)\b", re.I),
        "Human-apply gate (#3): agents may run `terraform plan`; humans execute `terraform apply`/`destroy`.",
    ),
    (
        re.compile(r"\bhelm\s+(?:install|upgrade|uninstall|rollback)\b", re.I),
        "Human-apply gate (#3): agents prepare Helm artifacts/dry-runs; humans execute live Helm mutations.",
    ),
    (
        re.compile(r"\bgit\s+push\b[^\n]*(?:--force(?:-with-lease)?|\s-f\b)", re.I),
        "Source-of-truth safety (#5): force-pushing is blocked by framework policy.",
    ),
    (
        re.compile(r"\brm\s+-[^\n]*r[^\n]*f[^\n]*\s+(?:/|~/?(?:\s|$))", re.I),
        "Destructive root/home deletion is blocked by framework policy.",
    ),
)

SECRET_ENV_PRINT_RE = re.compile(
    r"\b(?:echo|printf|printenv|env|set)\b[^\n]*\$\{?[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)[A-Z0-9_]*\}?",
    re.I,
)
SECRET_PRINTENV_NAME_RE = re.compile(
    r"\bprintenv\b[^\n]*\b[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)[A-Z0-9_]*\b",
    re.I,
)
BARE_ENV_DUMP_RE = re.compile(r"^\s*(?:env|printenv)(?:\s+-\S+)*\s*$", re.I)
SECRET_EXT_RE = re.compile(r"(?:^|[\s/\"'=])[^\s/\"'=]+\.(?:pem|key|p12|pfx)(?=$|[\s\"'])", re.I)
SHELL_SPLIT_RE = re.compile(r"(?:&&|\|\||;|\||\r?\n)")
INFRA_CLI_RE = re.compile(
    r"^\s*(?:(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)*(?:sudo\s+|env\s+)?)(?:gcloud|kubectl|terraform|helm|bq|psql|mysql|aws|az|docker)\b",
    re.I,
)


def _resolve_base_dir(payload: Dict[str, Any]) -> Optional[Path]:
    cwd_raw = payload.get("cwd")
    if isinstance(cwd_raw, str) and cwd_raw.strip():
        return Path(cwd_raw.strip())
    roots = payload.get("workspace_roots")
    if isinstance(roots, list) and roots and isinstance(roots[0], str) and roots[0].strip():
        return Path(roots[0].strip())
    for env_key in ("CLAUDE_PROJECT_DIR", "CURSOR_PROJECT_DIR"):
        env_val = os.environ.get(env_key, "").strip()
        if env_val:
            return Path(env_val)
    return None


def load_policy(base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Load `policy.json` from any supported hook location, falling back to safe defaults."""
    candidates: List[Path] = []
    search_roots = [r for r in (base_dir, Path.cwd()) if r is not None]
    for root in search_roots:
        candidates.extend(
            [
                root / ".github" / "hooks" / "policy.json",
                root / ".claude" / "hooks" / "policy.json",
                root / ".cursor" / "hooks" / "policy.json",
            ]
        )
    script_dir = Path(__file__).resolve().parent
    candidates.extend(
        [
            script_dir / "policy.json",
            script_dir.parent / "policy.json",
        ]
    )

    for path in candidates:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError):
                pass
    return {}


def is_cursor_payload(payload: Dict[str, Any]) -> bool:
    """Detect Cursor hook payloads so allow/deny JSON matches Cursor's strict schema."""
    event = str(payload.get("hook_event_name") or payload.get("hookEventName") or "").lower()
    if event in CURSOR_PRE_EVENTS or event in CURSOR_POST_EVENTS:
        return True
    if "cursor_version" in payload or "workspace_roots" in payload:
        return True
    return False


def _extract_command(tool_input: Any, payload: Optional[Dict[str, Any]] = None) -> str:
    if isinstance(tool_input, str):
        return tool_input
    if isinstance(tool_input, dict):
        for key in ("command", "CommandLine", "cmd", "script", "bash", "powershell", "input"):
            val = tool_input.get(key)
            if isinstance(val, str) and val.strip():
                return val
    if isinstance(payload, dict):
        val = payload.get("command")
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _extract_paths(tool_input: Any, payload: Optional[Dict[str, Any]] = None) -> List[str]:
    paths: List[str] = []
    if isinstance(tool_input, dict):
        for key in ("path", "Path", "filePath", "file_path", "target", "filename", "TargetFile"):
            val = tool_input.get(key)
            if isinstance(val, str) and val.strip():
                paths.append(val.strip())
    elif isinstance(tool_input, str) and tool_input.strip():
        paths.append(tool_input.strip())
    if isinstance(payload, dict):
        for key in ("file_path", "filePath", "path"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip() and val.strip() not in paths:
                paths.append(val.strip())
        attachments = payload.get("attachments")
        if isinstance(attachments, list):
            for att in attachments:
                if isinstance(att, dict):
                    fp = att.get("file_path")
                    if isinstance(fp, str) and fp.strip() and fp.strip() not in paths:
                        paths.append(fp.strip())
    return paths


def _split_shell_segments(cmd: str) -> List[str]:
    return [seg.strip() for seg in SHELL_SPLIT_RE.split(cmd) if seg.strip()]


def _is_dry_run(segment: str) -> bool:
    """Return True only for an explicit non-mutating --dry-run flag on this segment."""
    return bool(re.search(r"--dry-run(?:=(?:server|client|true))?(?=$|[\s\"'])", segment, re.I))


def _mentions_secret_file(text: str, secret_files: Tuple[str, ...]) -> Optional[str]:
    if not text:
        return None
    # Allow explicit template files such as .env.example / .env.sample / .env.template
    cleaned = re.sub(r"\.env\.(?:example|sample|template)\b", "", text, flags=re.I)
    for name in secret_files:
        if name.lower() == ".env":
            if re.search(r"(?:^|[\s/\"'=])\.env(?:\.[A-Za-z0-9._-]+)?(?=$|[\s\"'])", cleaned, re.I):
                return ".env"
        elif re.search(rf"(?:^|[\s/\"'=]){re.escape(name)}(?=$|[\s\"'])", cleaned, re.I):
            return name
    if SECRET_EXT_RE.search(cleaned):
        return "private key file (*.pem/*.key)"
    return None


def _matches_prod_identifier(segment: str, prod_ids: List[str]) -> Optional[str]:
    for pid in prod_ids:
        if not pid or ("{{" in pid and "}}" in pid):
            continue
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(pid)}(?![A-Za-z0-9])", segment, re.I):
            return pid
    return None


def evaluate_pre_tool_use(payload: Dict[str, Any], policy: Optional[Dict[str, Any]] = None) -> Tuple[bool, Optional[str]]:
    """Return (allowed, denial_reason)."""
    policy = policy or {}
    event_lower = str(payload.get("hook_event_name") or payload.get("hookEventName") or "").lower()
    tool_name = str(payload.get("tool_name") or payload.get("toolName") or "").lower()
    tool_input = payload.get("tool_input")
    if tool_input is None:
        tool_input = payload.get("toolArgs")
    if isinstance(tool_input, str):
        try:
            parsed = json.loads(tool_input)
            if isinstance(parsed, dict):
                tool_input = parsed
        except ValueError:
            pass

    secret_files = tuple(policy.get("protected_secret_files") or DEFAULT_SECRET_FILES)
    prod_ids = list(dict.fromkeys([*(policy.get("prod_identifiers") or []), *DEFAULT_PROD_IDENTIFIERS]))

    cmd = _extract_command(tool_input, payload)
    paths = _extract_paths(tool_input, payload)

    is_shell = (
        event_lower == "beforeshellexecution"
        or any(h in tool_name for h in SHELL_TOOL_HINTS)
        or bool(cmd)
    )
    is_file_tool = (
        event_lower in ("beforereadfile", "beforetabfileread")
        or any(h in tool_name for h in FILE_TOOL_HINTS)
        or bool(paths)
    )

    if is_file_tool:
        for path in paths:
            hit = _mentions_secret_file(path, secret_files)
            if hit:
                return False, f"Secrets guardrail (#11): direct access to protected secret file '{hit}' is blocked."

    if is_shell and cmd:
        for segment in _split_shell_segments(cmd):
            if (
                SECRET_ENV_PRINT_RE.search(segment)
                or SECRET_PRINTENV_NAME_RE.search(segment)
                or BARE_ENV_DUMP_RE.search(segment)
            ):
                return False, "Secrets guardrail (#11): printing or dumping secret environment variables is blocked."

            hit = _mentions_secret_file(segment, secret_files)
            if hit:
                return False, f"Secrets guardrail (#11): referencing protected secret file '{hit}' in shell commands is blocked."

            # Check mutating apply/deploy commands (allow explicit --dry-run on kubectl/helm only on the same segment)
            for pattern, reason in MUTATING_APPLY_PATTERNS:
                if pattern.search(segment):
                    if "kubectl" in pattern.pattern and _is_dry_run(segment):
                        continue
                    if "helm" in pattern.pattern and _is_dry_run(segment):
                        continue
                    prod_hit = _matches_prod_identifier(segment, prod_ids)
                    if prod_hit:
                        return False, f"Production safety (#1): mutating command targeting '{prod_hit}' is blocked. {reason}"
                    return False, reason

            # Also block mutating infra/cloud/DB CLI calls targeting prod explicitly
            prod_hit = _matches_prod_identifier(segment, prod_ids)
            if prod_hit and INFRA_CLI_RE.search(segment) and re.search(
                r"\b(create|update|delete|patch|replace|set|deploy|apply|destroy|write)\b", segment, re.I
            ):
                if not _is_dry_run(segment):
                    return (
                        False,
                        f"Production safety (#1): mutating operation mentioning '{prod_hit}' is blocked; prod is strictly read-only.",
                    )

    return True, None


def evaluate_post_tool_use(payload: Dict[str, Any]) -> Optional[str]:
    """Return optional warning context after a file-editing tool finishes."""
    tool_input = payload.get("tool_input")
    if tool_input is None:
        tool_input = payload.get("toolArgs")
    if isinstance(tool_input, str):
        try:
            parsed = json.loads(tool_input)
            if isinstance(parsed, dict):
                tool_input = parsed
        except ValueError:
            pass

    base_dir = _resolve_base_dir(payload)

    for raw_path in _extract_paths(tool_input, payload):
        norm = raw_path.replace("\\", "/")
        if ".github/agent-outputs/" in norm and norm.endswith(".md"):
            p = Path(raw_path)
            if not p.is_absolute() and base_dir is not None:
                p = base_dir / p
            if p.is_file():
                try:
                    first_line = p.read_text(encoding="utf-8", errors="ignore").lstrip().splitlines()[0]
                except IndexError:
                    first_line = ""
                if first_line.startswith("---"):
                    return (
                        f"Output formatting check: '{raw_path}' starts with '---'. "
                        "Files in .github/agent-outputs/ must start with a `#` heading to prevent Markdown previewer errors."
                    )
    return None


def _allow_response(is_cursor: bool) -> Dict[str, Any]:
    if is_cursor:
        return {"permission": "allow"}
    return {}


def _deny_response(event_name: str, reason: str, *, is_cursor: bool = False) -> Dict[str, Any]:
    if is_cursor:
        return {
            "permission": "deny",
            "user_message": reason,
            "agent_message": reason,
        }
    return {
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
        "hookSpecificOutput": {
            "hookEventName": event_name or "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        },
    }


def _post_warning_response(event_name: str, warning: str, *, is_cursor: bool = False) -> Dict[str, Any]:
    if is_cursor:
        return {"additional_context": warning}
    return {
        "hookSpecificOutput": {
            "hookEventName": event_name or "PostToolUse",
            "additionalContext": warning,
        }
    }


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        print("{}")
        return 0
    try:
        payload = json.loads(raw)
    except ValueError:
        reason = "Malformed JSON hook input; failing closed."
        print(json.dumps(_deny_response("PreToolUse", reason)))
        print(reason, file=sys.stderr)
        return 2

    if not isinstance(payload, dict):
        reason = "Hook input must be a JSON object; failing closed."
        print(json.dumps(_deny_response("PreToolUse", reason)))
        print(reason, file=sys.stderr)
        return 2

    event_name = str(payload.get("hook_event_name") or payload.get("hookEventName") or "PreToolUse")
    lowered = event_name.lower()
    cursor_mode = is_cursor_payload(payload)

    if lowered == "pretooluse" or lowered in CURSOR_PRE_EVENTS:
        policy = load_policy(_resolve_base_dir(payload))
        allowed, reason = evaluate_pre_tool_use(payload, policy)
        if not allowed:
            final_reason = reason or "Blocked by framework policy."
            print(json.dumps(_deny_response(event_name, final_reason, is_cursor=cursor_mode)))
            print(final_reason, file=sys.stderr)
            return 2
        print(json.dumps(_allow_response(cursor_mode)))
        return 0

    if lowered == "posttooluse" or lowered in CURSOR_POST_EVENTS:
        warning = evaluate_post_tool_use(payload)
        if warning:
            print(json.dumps(_post_warning_response(event_name, warning, is_cursor=cursor_mode)))
        else:
            print("{}")
        return 0

    print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
