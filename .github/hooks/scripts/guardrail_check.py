#!/usr/bin/env python3
"""Universal deterministic runtime guardrail hook for multi-IDE coding agents.

Enforces core Operating Contract invariants outside the LLM prompt:
- Rule #1 & #3: Block live apply/deploy/mutation commands (especially prod)
- Rule #11: Block secret file reads/prints or credential exfiltration
- Rule #6 / Agent Outputs: Warn when `.github/agent-outputs/*.md` starts with `---`

Supported harnesses (auto-detected from stdin JSON payload):
- VS Code GitHub Copilot (`PreToolUse`, `PostToolUse`, `tool_name`, `tool_input`)
- GitHub Copilot CLI (`PreToolUse` with `tool_name`/`tool_input` and no `transcript_path`, or
  `preToolUse` with `toolName`/`toolArgs`)
- Claude Code (`PreToolUse`, `PostToolUse`, `tool_name`, `tool_input`, `CLAUDE_PROJECT_DIR`)
- Cursor IDE & CLI (`preToolUse`, `postToolUse`, `beforeShellExecution`, `beforeReadFile`,
  `beforeTabFileRead`, `afterFileEdit`, `cursor_version`, `workspace_roots`)

Fails closed on policy violations: JSON deny + stderr reason + exit 2. GitHub Copilot CLI only
shows the reason from exit-0 JSON, so for it the deny exits 0.
"""

from __future__ import annotations

import json
import os
import re
import shlex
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

SECRET_ENV_PRINT_RE = re.compile(
    r"\b(?:echo|printf|printenv|env|set|write-output|write-host)\b[^\n]*\$(?:env:)?\{?[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)[A-Z0-9_]*\}?",
    re.I,
)
SECRET_PRINTENV_NAME_RE = re.compile(
    r"\bprintenv\b[^\n]*\b[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)[A-Z0-9_]*\b",
    re.I,
)
BARE_ENV_DUMP_RE = re.compile(
    r"^\s*(?:(?:env|printenv)(?:\s+-\S+)*|set|export(?:\s+-p)?|declare\s+-[A-Za-z]*[px][A-Za-z]*"
    r"|typeset(?:\s+-\S+)*|compgen\s+-[ev])\s*$",
    re.I,
)
ENV_DUMP_ANYWHERE_RE = re.compile(
    r"/proc/[^/\s]+/environ\b|\b(?:gci|ls|dir|get-childitem|get-item)\s+env:", re.I
)
_SECRET_BOUNDARY = r"[\s/\\\"'=*]"
SECRET_EXT_RE = re.compile(
    rf"(?:^|{_SECRET_BOUNDARY})[^\s/\\\"'=]+\.(?:pem|key|p12|pfx|ppk)(?=$|[\s\"'])", re.I
)
# SSH private keys have no extension (`~/.ssh/id_ed25519`); their `.pub` halves stay readable.
SSH_PRIVATE_KEY_RE = re.compile(
    rf"(?:^|{_SECRET_BOUNDARY})id_(?:rsa|dsa|ecdsa|ed25519)(?:_sk)?(?=$|[\s\"'])", re.I
)
# Quote-unaware on purpose: splitting inside a `bash -c "a; b"` string is the conservative choice.
# `&` (background) and `$(`/backticks/parens start new commands too.
SHELL_SPLIT_RE = re.compile(r"(?:&&|\|\||\|&|;|\||&|\r?\n|\$\(|`|\(|\))")

INFRA_TOOLS = frozenset(
    {
        "gcloud", "gsutil", "kubectl", "terraform", "helm", "bq", "psql", "mysql",
        "aws", "az", "docker", "sqlcmd", "mongosh", "mongo", "redis-cli", "cqlsh",
    }
)
INFRA_MUTATING_VERB_RE = re.compile(
    r"\b(create|update|delete|patch|replace|set|deploy|apply|destroy|write|rm|rb|mb|drop|truncate|insert"
    r"|merge|alter|grant|revoke|mv|cp|sync|load|import|restore|remove|purge|put|upsert|rename|scale"
    r"|restart|stop|kill|del|flushall|flushdb)\b",
    re.I,
)

# (tool, mutating subcommand sequences, reason, --dry-run exempts)
MUTATING_SUBCOMMANDS: Tuple[Tuple[str, Tuple[Tuple[str, ...], ...], str, bool], ...] = (
    (
        "gcloud",
        (
            ("run", "deploy"),
            ("run", "services", "replace"),
            ("run", "services", "delete"),
            ("run", "services", "update"),
            ("run", "services", "update-traffic"),
            ("run", "jobs", "deploy"),
            ("run", "jobs", "delete"),
            ("run", "jobs", "update"),
            ("run", "jobs", "execute"),
        ),
        "Human-apply gate (#3): agents prepare Cloud Run artifacts; humans run live deploy/replace commands.",
        False,
    ),
    (
        "kubectl",
        (
            ("apply",), ("delete",), ("patch",), ("scale",), ("replace",), ("create",), ("edit",),
            ("set",), ("label",), ("annotate",), ("drain",), ("cordon",), ("uncordon",), ("taint",),
            ("autoscale",), ("expose",), ("run",), ("rollout", "undo"), ("rollout", "restart"),
        ),
        "Human-apply gate (#3): agents may run read-only `kubectl diff --dry-run=server`; humans apply live cluster changes.",
        True,
    ),
    (
        "terraform",
        (
            ("apply",), ("destroy",), ("import",), ("taint",), ("untaint",),
            ("state", "rm"), ("state", "mv"), ("state", "push"),
        ),
        "Human-apply gate (#3): agents may run `terraform plan`; humans execute `terraform apply`/`destroy`.",
        False,
    ),
    (
        "helm",
        (("install",), ("upgrade",), ("uninstall",), ("delete",), ("rollback",)),
        "Human-apply gate (#3): agents prepare Helm artifacts/dry-runs; humans execute live Helm mutations.",
        True,
    ),
)
_GCLOUD_RELEASE_TRACKS = {"alpha", "beta"}
_RECURSE_AFTER = {"-c", "-lc", "-ic", "-xc", "eval", "-command", "-encodedcommand"}
FORCE_PUSH_REASON = "Source-of-truth safety (#5): force-pushing is blocked by framework policy."
BRANCH_DELETE_REASON = "Source-of-truth safety (#5): deleting remote branches with `git push` is blocked; a human deletes branches."
RM_ROOT_REASON = "Destructive root/home deletion is blocked by framework policy."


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
        for key in ("path", "Path", "filePath", "file_path", "notebook_path", "glob", "target", "filename", "TargetFile"):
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


def _tokens(segment: str) -> List[str]:
    """Shell-like tokens with quotes removed; drops a trailing `# comment`."""
    try:
        lex = shlex.shlex(segment, posix=True)
        lex.whitespace_split = True
        lex.commenters = ""
        raw = list(lex)
    except ValueError:
        raw = segment.replace('"', " ").replace("'", " ").split()
    out: List[str] = []
    for tok in raw:
        if tok.startswith("#"):
            break
        out.append(tok)
    return out


def _tool_name(token: str) -> str:
    name = token.lstrip("{!").replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def _is_dry_run(tokens: List[str]) -> bool:
    """True only for an explicit non-mutating dry-run flag outside any comment."""
    for tok in tokens:
        low = tok.lower()
        if low in ("--dry-run", "--dry-run=server", "--dry-run=client", "--dry-run=true"):
            return True
        if low in ("--dry_run", "--dry_run=true"):
            return True
    return False


def _subcommand_words(tokens: List[str], start: int, known_first: set) -> List[str]:
    """Positional words after tokens[start], skipping global flags and their probable values."""
    words: List[str] = []
    maybe_value = False
    for tok in tokens[start + 1 :]:
        if tok.startswith("-"):
            maybe_value = "=" not in tok
            continue
        low = tok.lower()
        if not words and maybe_value and low not in known_first:
            maybe_value = False
            continue
        maybe_value = False
        words.append(low)
    return words


def _check_mutating_subcommands(tokens: List[str]) -> Optional[str]:
    for tool, sequences, reason, dry_ok in MUTATING_SUBCOMMANDS:
        known_first = {seq[0] for seq in sequences} | {"get", "describe", "diff", "logs", "plan", "list", "template", "show", "version", "config", "auth"}
        for idx, tok in enumerate(tokens):
            if _tool_name(tok) != tool:
                continue
            words = _subcommand_words(tokens, idx, known_first)
            if tool == "gcloud":
                while words and words[0] in _GCLOUD_RELEASE_TRACKS:
                    words = words[1:]
            for seq in sequences:
                # Multi-word groups may have flag values in between (`gcloud run --region us deploy`).
                window = iter(words[: len(seq) + 2]) if len(seq) > 1 else iter(words[:1])
                if words and words[0] == seq[0] and all(w in window for w in seq):
                    if dry_ok and _is_dry_run(tokens):
                        break
                    return reason
    return None


def _check_force_push(tokens: List[str]) -> Optional[str]:
    for idx, tok in enumerate(tokens):
        if _tool_name(tok) != "git":
            continue
        rest = tokens[idx + 1 :]
        positional = [t for t in rest if not t.startswith("-")]
        if "push" not in positional:
            continue
        after = rest[rest.index("push") + 1 :]
        for t in after:
            low = t.lower()
            if low.startswith("--force") or low == "--mirror":
                return FORCE_PUSH_REASON
            if re.fullmatch(r"-[A-Za-z]*f[A-Za-z]*", t):
                return FORCE_PUSH_REASON
            if t.startswith("+"):
                return FORCE_PUSH_REASON
            if low in ("--delete", "-d", "--prune") or (t.startswith(":") and len(t) > 1):
                return BRANCH_DELETE_REASON
    return None


_DANGEROUS_RM_TARGET_RE = re.compile(
    r"^(?:/|/[^/]+|~|~/?|\$HOME|\$\{HOME\}|\.|\.\.|[A-Za-z]:[\\/]?)$"
)


def _check_rm_root(tokens: List[str]) -> Optional[str]:
    for idx, tok in enumerate(tokens):
        if _tool_name(tok) != "rm":
            continue
        rest = tokens[idx + 1 :]
        if "--no-preserve-root" in rest:
            return RM_ROOT_REASON
        recursive = any(
            t in ("--recursive",) or (re.fullmatch(r"-[A-Za-z]+", t) and re.search(r"[rR]", t)) for t in rest
        )
        if not recursive:
            continue
        for t in rest:
            if t.startswith("-"):
                continue
            norm = t
            while len(norm) > 1 and (norm.endswith("/*") or norm.endswith("/") or norm.endswith("*")):
                norm = norm[:-2] if norm.endswith("/*") else norm[:-1]
            if norm in ("", "*") or _DANGEROUS_RM_TARGET_RE.match(norm):
                return RM_ROOT_REASON
    return None


def _evaluate_shell(cmd: str, prod_ids: List[str], secret_files: Tuple[str, ...], depth: int = 0) -> Optional[str]:
    if depth > 3:
        return None
    for segment in _split_shell_segments(cmd):
        if (
            SECRET_ENV_PRINT_RE.search(segment)
            or SECRET_PRINTENV_NAME_RE.search(segment)
            or BARE_ENV_DUMP_RE.search(segment)
            or ENV_DUMP_ANYWHERE_RE.search(segment)
        ):
            return "Secrets guardrail (#11): printing or dumping secret environment variables is blocked."

        hit = _mentions_secret_file(segment, secret_files)
        if hit:
            return f"Secrets guardrail (#11): referencing protected secret file '{hit}' in shell commands is blocked."

        tokens = _tokens(segment)
        prod_hit = _matches_prod_identifier(" ".join(tokens), prod_ids)

        reason = _check_mutating_subcommands(tokens) or _check_force_push(tokens) or _check_rm_root(tokens)
        if reason:
            if prod_hit:
                return f"Production safety (#1): mutating command targeting '{prod_hit}' is blocked. {reason}"
            return reason

        # Any mutating infra/cloud/DB CLI call that mentions prod is blocked, wherever the tool sits
        # (after `time`, `xargs`, `nohup`, env assignments, ...).
        if prod_hit and any(_tool_name(t) in INFRA_TOOLS for t in tokens):
            if INFRA_MUTATING_VERB_RE.search(" ".join(tokens)) and not _is_dry_run(tokens):
                return (
                    f"Production safety (#1): mutating operation mentioning '{prod_hit}' is blocked; "
                    "prod is strictly read-only."
                )

        # Re-check command strings handed to another shell (`bash -c "..."`, `eval "..."`).
        for prev, tok in zip(tokens, tokens[1:]):
            if prev.lower() in _RECURSE_AFTER:
                nested = _evaluate_shell(tok, prod_ids, secret_files, depth + 1)
                if nested:
                    return nested
    return None


def _mentions_secret_file(text: str, secret_files: Tuple[str, ...]) -> Optional[str]:
    if not text:
        return None
    # Allow explicit template files such as .env.example / .env.sample / .env.template
    cleaned = re.sub(r"\.env\.(?:example|sample|template)\b", "", text, flags=re.I)
    for name in secret_files:
        if name.lower() == ".env":
            if re.search(rf"(?:^|{_SECRET_BOUNDARY})\.env(?:\.[A-Za-z0-9._-]+)?(?=$|[\s\"'])", cleaned, re.I):
                return ".env"
        elif re.search(rf"(?:^|{_SECRET_BOUNDARY}){re.escape(name)}(?=$|[\s\"'])", cleaned, re.I):
            return name
    if SECRET_EXT_RE.search(cleaned):
        return "private key file (*.pem/*.key)"
    if SSH_PRIVATE_KEY_RE.search(cleaned):
        return "SSH private key (id_*)"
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
        reason = _evaluate_shell(cmd, prod_ids, secret_files)
        if reason:
            return False, reason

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


def is_copilot_cli_payload(payload: Dict[str, Any]) -> bool:
    """GitHub Copilot CLI sends Claude-shaped payloads but, unlike Claude Code, no `transcript_path`.

    Copilot CLI drops stdout on exit 2 and shows only "hook exited with code 2", so for it a deny is
    exit 0 plus the top-level `permissionDecision` JSON, which it shows with the reason. Misdetection
    in either direction still blocks: Claude Code honours the same JSON on exit 0, Copilot denies on exit 2.
    """
    if "transcript_path" in payload or "transcriptPath" in payload:
        return False
    return "timestamp" in payload or "toolName" in payload or "toolArgs" in payload


def _deny_exit_code(payload: Dict[str, Any], is_cursor: bool) -> int:
    return 0 if not is_cursor and is_copilot_cli_payload(payload) else 2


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
            return _deny_exit_code(payload, cursor_mode)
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
