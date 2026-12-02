#!/usr/bin/env python3
"""Bootstrap and adapt copilot-agent-framework into one or more IDE/agent targets.

Supported targets (`--targets` or `"targets"` in `framework.config.json`):
- `copilot` (default): VS Code GitHub Copilot Chat, Copilot CLI, Copilot coding agent
- `claude`: Claude Code (`CLAUDE.md`, `.claude/agents/`, `.claude/rules/`, `.claude/skills/`, `.claude/settings.json` hooks)
- `cursor`: Cursor IDE & CLI (`.cursor/rules/*.mdc`, `.cursor/agents/`, `.cursor/skills/`, `.cursor/hooks.json`)
- `codex`: OpenAI Codex (`AGENTS.md` + `.agents/skills/*/SKILL.md`)

Non-destructively installs or updates framework-managed files (preserving existing
repo workflows, CODEOWNERS, `.claude/settings.json` user settings, and `.cursor/hooks.json`
entries unless `--clean` is explicitly passed), replaces all template placeholders,
applies optional `tools_overrides` / `model_tiers`, and validates the generated output.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from validate_framework import (
    OPTIONAL_ARCHETYPES,
    SUPPORTED_TARGETS,
    parse_frontmatter,
    validate_instance,
)


CORE_PLACEHOLDERS = (
    "SYSTEM_NAME",
    "VERSION",
    "ARTIFACT",
    "PLATFORM",
    "ENVIRONMENTS",
    "PROD_ENV",
    "GENERATION_METHOD",
    "LIVE_MODE",
    "OFFLINE_MODE",
    "STANDALONE_TRIGGER",
    "STANDALONE_AUTH",
)

MANAGED_GITHUB_SUBDIRS = (
    "agents",
    "skills",
    "hooks",
    "instructions",
    "knowledge-layer",
)

MANAGED_GITHUB_FILES = (
    "copilot-instructions.md",
    "workflows/copilot-setup-steps.yml",
)

TEXT_SUFFIXES = {".md", ".json", ".yml", ".yaml", ".py", ".mdc"}

CLAUDE_TOOL_MAP: Dict[str, List[str]] = {
    "read": ["Read"],
    "search": ["Grep", "Glob"],
    "edit": ["Edit", "Write"],
    "execute": ["Bash"],
    "agent": ["Agent"],
    "web": ["WebFetch", "WebSearch"],
}

AGENT_PRELOADED_SKILLS: Dict[str, List[str]] = {
    "Deployment": ["human-apply-gate"],
    "RunAudit": ["run-audit-rubric"],
}


def render_text(content: str, mapping: Dict[str, str]) -> str:
    for key, val in mapping.items():
        content = content.replace(f"{{{{{key}}}}}", val)
    return content


def normalize_targets(raw_targets: Sequence[str] | None) -> List[str]:
    if not raw_targets:
        return ["copilot"]
    expanded: List[str] = []
    for item in raw_targets:
        for part in str(item).split(","):
            tok = part.strip().lower()
            if not tok:
                continue
            if tok == "all":
                expanded.extend(SUPPORTED_TARGETS)
            else:
                expanded.append(tok)
    deduped = list(dict.fromkeys(expanded))
    unknown = [t for t in deduped if t not in SUPPORTED_TARGETS]
    if unknown:
        raise ValueError(
            f"Unknown targets: {', '.join(unknown)}. Supported: {', '.join(SUPPORTED_TARGETS)}, all"
        )
    return deduped or ["copilot"]


def _build_policy(mapping: Dict[str, str]) -> Dict[str, Any]:
    prod_tokens = [p.strip() for p in mapping["PROD_ENV"].split(",") if p.strip()]
    prod_ids = list(dict.fromkeys([*prod_tokens, "prod", "production"]))
    return {
        "system_name": mapping["SYSTEM_NAME"],
        "prod_identifiers": prod_ids,
        "protected_secret_files": [".env", "token.json", "client_secret.json", "credentials.json"],
    }


def _load_rendered_agents(
    template_root: Path,
    mapping: Dict[str, str],
    selected_optional: List[str],
    tools_overrides: Dict[str, List[str]],
    model_tiers: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Parse and render canonical agent definitions into structured specs."""
    agents_dir = template_root / ".github" / "agents"
    specs: List[Dict[str, Any]] = []
    for apath in sorted(agents_dir.glob("*.agent.md")):
        stem = apath.name.replace(".agent.md", "")
        if stem in OPTIONAL_ARCHETYPES and stem not in selected_optional:
            continue
        rendered = render_text(apath.read_text(encoding="utf-8"), mapping)
        fm, body, err = parse_frontmatter(rendered)
        if err or fm is None:
            raise ValueError(f"Failed to parse canonical agent {apath.name}: {err}")

        name = str(fm.get("name") or stem)
        tools = list(tools_overrides.get(name, fm.get("tools") or []))
        if not tools:
            raise ValueError(f"Agent '{name}' has an empty tools list")
        model = model_tiers.get(name) or fm.get("model")
        if model is not None:
            model = str(model).strip()

        clean_body = body.lstrip("\n")
        if name == "Orchestrator" and selected_optional:
            extras_md = ", ".join(f"`{a}`" for a in selected_optional)
            clean_body = re.sub(
                r"(## Managed agents \(closed list\)\n[^\n.]+)(\.)",
                lambda m: f"{m.group(1)}, {extras_md}{m.group(2)}",
                clean_body,
                count=1,
            )
        specs.append(
            {
                "filename": apath.name,
                "name": name,
                "description": str(fm.get("description") or ""),
                "tools": tools,
                "model": model,
                "user_invocable": bool(fm.get("user-invocable", False)),
                "body": clean_body,
            }
        )

    known_names = {s["name"] for s in specs}
    for key in tools_overrides:
        if key not in known_names:
            raise ValueError(f"tools_overrides references unknown or unselected agent '{key}'")
    for key in model_tiers:
        if key not in known_names:
            raise ValueError(f"model_tiers references unknown or unselected agent '{key}'")
    return specs


def _load_rendered_instructions(template_root: Path, mapping: Dict[str, str]) -> List[Dict[str, str]]:
    instr_dir = template_root / ".github" / "instructions"
    items: List[Dict[str, str]] = []
    if not instr_dir.is_dir():
        return items
    for ipath in sorted(instr_dir.glob("*.instructions.md")):
        rendered = render_text(ipath.read_text(encoding="utf-8"), mapping)
        fm, body, err = parse_frontmatter(rendered)
        if err or fm is None:
            raise ValueError(f"Failed to parse canonical instruction {ipath.name}: {err}")
        items.append(
            {
                "stem": ipath.name.replace(".instructions.md", ""),
                "name": str(fm.get("name") or ipath.stem),
                "description": str(fm.get("description") or ""),
                "applyTo": str(fm.get("applyTo") or "**"),
                "body": body.lstrip("\n"),
            }
        )
    return items


def _copy_rendered_skills(
    template_root: Path,
    dest_skills_dir: Path,
    mapping: Dict[str, str],
    *,
    include_adapt_skill: bool,
) -> None:
    src_skills = template_root / ".github" / "skills"
    if not src_skills.is_dir():
        return
    if dest_skills_dir.exists():
        shutil.rmtree(dest_skills_dir)
    shutil.copytree(src_skills, dest_skills_dir)

    adapt_skill = dest_skills_dir / "adapt-framework"
    if adapt_skill.exists() and not include_adapt_skill:
        shutil.rmtree(adapt_skill)

    for path in dest_skills_dir.rglob("*"):
        if path.is_file() and path.suffix in TEXT_SUFFIXES:
            path.write_text(render_text(path.read_text(encoding="utf-8"), mapping), encoding="utf-8")


def _copy_canonical_core(template_root: Path, dest_dir: Path, mapping: Dict[str, str]) -> None:
    """Always install AGENTS.md, the Operating Contract, and .gitignore (if absent)."""
    contract_src = template_root / ".github" / "knowledge-layer" / "AGENT_OPERATING_CONTRACT.md"
    contract_dst = dest_dir / ".github" / "knowledge-layer" / "AGENT_OPERATING_CONTRACT.md"
    contract_dst.parent.mkdir(parents=True, exist_ok=True)
    contract_dst.write_text(render_text(contract_src.read_text(encoding="utf-8"), mapping), encoding="utf-8")

    agents_md_src = template_root / "AGENTS.md"
    (dest_dir / "AGENTS.md").write_text(
        render_text(agents_md_src.read_text(encoding="utf-8"), mapping),
        encoding="utf-8",
    )

    if not (dest_dir / ".gitignore").exists() and (template_root / ".gitignore").exists():
        shutil.copy2(template_root / ".gitignore", dest_dir / ".gitignore")


def _sync_orchestrator_optional_archetypes(orch_path: Path, selected_optional: List[str]) -> None:
    if not selected_optional or not orch_path.is_file():
        return
    orch_txt = orch_path.read_text(encoding="utf-8")

    extras_yaml = ", ".join(f"'{a}'" for a in selected_optional)
    orch_txt, count = re.subn(
        r"^(agents:\s*\[[^\]]*)\]$",
        lambda m: f"{m.group(1)}, {extras_yaml}]",
        orch_txt,
        count=1,
        flags=re.M,
    )
    if count == 0:
        raise ValueError("Could not locate 'agents: [...]' allowlist in Orchestrator.agent.md")

    extras_md = ", ".join(f"`{a}`" for a in selected_optional)
    orch_txt = re.sub(
        r"(## Managed agents \(closed list\)\n[^\n.]+)(\.)",
        lambda m: f"{m.group(1)}, {extras_md}{m.group(2)}",
        orch_txt,
        count=1,
    )
    orch_path.write_text(orch_txt, encoding="utf-8")


def _apply_copilot_overrides(
    agents_dir: Path,
    tools_overrides: Dict[str, List[str]],
    model_tiers: Dict[str, str],
) -> None:
    for agent_name, tools in tools_overrides.items():
        if not isinstance(tools, list) or not tools:
            raise ValueError(f"tools_overrides['{agent_name}'] must be a non-empty list of tool names")
        apath = agents_dir / f"{agent_name}.agent.md"
        if not apath.is_file():
            raise ValueError(f"tools_overrides references unknown or unselected agent '{agent_name}'")
        txt = apath.read_text(encoding="utf-8")
        rendered_tools = "[" + ", ".join(f"'{t}'" for t in tools) + "]"
        txt, count = re.subn(r"^tools:\s*\[[^\]]*\]$", f"tools: {rendered_tools}", txt, count=1, flags=re.M)
        if count == 0:
            raise ValueError(f"Could not locate 'tools:' line in {apath.name}")
        apath.write_text(txt, encoding="utf-8")

    for agent_name, model_name in model_tiers.items():
        if not isinstance(model_name, str) or not model_name.strip():
            raise ValueError(f"model_tiers['{agent_name}'] must be a non-empty string")
        apath = agents_dir / f"{agent_name}.agent.md"
        if not apath.is_file():
            raise ValueError(f"model_tiers references unknown or unselected agent '{agent_name}'")
        txt = apath.read_text(encoding="utf-8")
        if re.search(r"^model:\s*", txt, flags=re.M):
            txt = re.sub(r"^model:\s*.*$", f"model: '{model_name.strip()}'", txt, count=1, flags=re.M)
        else:
            txt, count = re.subn(
                r"^(description:\s*.*)$",
                lambda m: f"{m.group(1)}\nmodel: '{model_name.strip()}'",
                txt,
                count=1,
                flags=re.M,
            )
            if count == 0:
                raise ValueError(f"Could not locate 'description:' line in {apath.name}")
        apath.write_text(txt, encoding="utf-8")


def _emit_copilot_target(
    template_root: Path,
    dest_dir: Path,
    mapping: Dict[str, str],
    selected_optional: List[str],
    tools_overrides: Dict[str, List[str]],
    model_tiers: Dict[str, str],
    *,
    include_framework_ci: bool,
    include_adapt_skill: bool,
    clean: bool,
) -> None:
    template_github = template_root / ".github"
    dest_github = dest_dir / ".github"
    if clean and dest_github.exists():
        shutil.rmtree(dest_github)
    dest_github.mkdir(parents=True, exist_ok=True)

    for subdir in MANAGED_GITHUB_SUBDIRS:
        src = template_github / subdir
        dst = dest_github / subdir
        if src.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst)

    files_to_copy = list(MANAGED_GITHUB_FILES)
    if include_framework_ci:
        files_to_copy.append("workflows/ci.yml")
    for rel in files_to_copy:
        src = template_github / rel
        dst = dest_github / rel
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    for archetype in OPTIONAL_ARCHETYPES - set(selected_optional):
        p = dest_github / "agents" / f"{archetype}.agent.md"
        if p.exists():
            p.unlink()

    adapt_skill = dest_github / "skills" / "adapt-framework"
    if adapt_skill.exists() and not include_adapt_skill:
        shutil.rmtree(adapt_skill)

    managed_paths: List[Path] = []
    for subdir in MANAGED_GITHUB_SUBDIRS:
        sub_path = dest_github / subdir
        if sub_path.is_dir():
            managed_paths.extend(sub_path.rglob("*"))
    for rel in files_to_copy:
        fpath = dest_github / rel
        if fpath.is_file():
            managed_paths.append(fpath)

    for path in managed_paths:
        if path.is_file() and path.suffix in TEXT_SUFFIXES:
            path.write_text(render_text(path.read_text(encoding="utf-8"), mapping), encoding="utf-8")

    _sync_orchestrator_optional_archetypes(dest_github / "agents" / "Orchestrator.agent.md", selected_optional)
    _apply_copilot_overrides(dest_github / "agents", tools_overrides, model_tiers)

    policy_path = dest_github / "hooks" / "policy.json"
    if policy_path.is_file():
        policy_path.write_text(json.dumps(_build_policy(mapping), indent=2) + "\n", encoding="utf-8")


def _map_claude_tools(tools: Sequence[str]) -> Tuple[List[str], List[str]]:
    mapped: List[str] = []
    for t in tools:
        if t in CLAUDE_TOOL_MAP:
            mapped.extend(CLAUDE_TOOL_MAP[t])
        elif str(t).startswith("mcp:"):
            server = str(t).split(":", 1)[1].strip()
            if server:
                mapped.append(f"mcp__{server}__*")
        elif t == "*":
            mapped = []
            break
    mapped = list(dict.fromkeys(mapped))
    disallowed = ["Bash"] if "execute" not in tools and "*" not in tools else []
    return mapped, disallowed


def _merge_claude_settings(settings_path: Path) -> None:
    data: Dict[str, Any] = {}
    if settings_path.is_file():
        try:
            loaded = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except ValueError as exc:
            raise ValueError(f"Existing {settings_path} is not valid JSON: {exc}") from exc

    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError(f"Existing {settings_path} has non-object 'hooks' field")

    cmd = 'python3 "${CLAUDE_PROJECT_DIR}/.claude/hooks/guardrail_check.py"'
    desired = {
        "PreToolUse": {
            "matcher": "Bash|Read|Edit|MultiEdit|Write|NotebookEdit|Grep|Glob",
            "hooks": [{"type": "command", "command": cmd, "timeout": 10}],
        },
        "PostToolUse": {
            "matcher": "Edit|MultiEdit|Write|NotebookEdit",
            "hooks": [{"type": "command", "command": cmd, "timeout": 10}],
        },
    }

    for event, entry in desired.items():
        group_list = hooks.setdefault(event, [])
        if not isinstance(group_list, list):
            raise ValueError(f"Existing {settings_path} has non-list hooks.{event}")
        already_present = any(
            isinstance(g, dict)
            and any(
                isinstance(h, dict) and "guardrail_check.py" in str(h.get("command", ""))
                for h in (g.get("hooks") or [])
            )
            for g in group_list
        )
        if not already_present:
            group_list.append(entry)

    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _emit_claude_target(
    template_root: Path,
    dest_dir: Path,
    mapping: Dict[str, str],
    agent_specs: List[Dict[str, Any]],
    instructions: List[Dict[str, str]],
    *,
    include_adapt_skill: bool,
    clean: bool,
) -> None:
    dest_claude = dest_dir / ".claude"
    if clean and dest_claude.exists():
        shutil.rmtree(dest_claude)
    dest_claude.mkdir(parents=True, exist_ok=True)

    # 1. Lean root CLAUDE.md pointer (avoids duplicating the 12-rule contract)
    claude_md = (
        f"# CLAUDE.md — {mapping['SYSTEM_NAME']} v{mapping['VERSION']}\n\n"
        "This repository uses the governed multi-agent generation framework. "
        "Read [AGENTS.md](AGENTS.md) and "
        "[.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md](.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md) "
        "before acting.\n\n"
        "- **Production safety:** `{prod}` is strictly read-only; generate and test only in `{envs}`.\n"
        "- **Human-apply gate:** Prepare `{artifact}` exclusively via `{method}`; a human executes every live apply.\n"
        "- **Subagents:** Custom least-privilege subagents live in `.claude/agents/`; start pipeline tasks with `Orchestrator`.\n"
        "- **Skills & Hooks:** On-demand playbooks live in `.claude/skills/`; deterministic `PreToolUse`/`PostToolUse` guardrails are configured in `.claude/settings.json`.\n"
    ).format(
        prod=mapping["PROD_ENV"],
        envs=mapping["ENVIRONMENTS"],
        artifact=mapping["ARTIFACT"],
        method=mapping["GENERATION_METHOD"],
    )
    (dest_dir / "CLAUDE.md").write_text(claude_md, encoding="utf-8")

    # 2. Subagents (.claude/agents/<name>.md)
    agents_out = dest_claude / "agents"
    if agents_out.exists():
        shutil.rmtree(agents_out)
    agents_out.mkdir(parents=True, exist_ok=True)

    for spec in agent_specs:
        mapped_tools, disallowed = _map_claude_tools(spec["tools"])
        fm_lines = [
            "---",
            f"name: {spec['name']}",
            f"description: {spec['description']}",
        ]
        if mapped_tools:
            fm_lines.append(f"tools: {', '.join(mapped_tools)}")
        if disallowed:
            fm_lines.append(f"disallowedTools: {', '.join(disallowed)}")
        if spec.get("model"):
            fm_lines.append(f"model: {spec['model']}")
        skills_for_agent = AGENT_PRELOADED_SKILLS.get(spec["name"])
        if skills_for_agent:
            fm_lines.append("skills:")
            for s in skills_for_agent:
                fm_lines.append(f"  - {s}")
        fm_lines.append("---")
        body = spec["body"].replace(".github/skills/", ".claude/skills/")
        (agents_out / f"{spec['name']}.md").write_text("\n".join(fm_lines) + "\n" + body, encoding="utf-8")

    # 3. Path-scoped rules (.claude/rules/<name>.md using Claude Code `paths:` frontmatter)
    rules_out = dest_claude / "rules"
    if rules_out.exists():
        shutil.rmtree(rules_out)
    rules_out.mkdir(parents=True, exist_ok=True)
    for instr in instructions:
        glob = instr["applyTo"]
        if glob == ".github/agents/**/*.agent.md":
            glob = ".claude/agents/**/*.md"
        elif glob == ".github/skills/**":
            glob = ".claude/skills/**"
        body = instr["body"].replace(".github/agents/", ".claude/agents/").replace(".github/skills/", ".claude/skills/")
        content = f'---\npaths:\n  - "{glob}"\n---\n{body}'
        (rules_out / f"{instr['stem']}.md").write_text(content, encoding="utf-8")

    # 4. Skills (.claude/skills/)
    _copy_rendered_skills(template_root, dest_claude / "skills", mapping, include_adapt_skill=include_adapt_skill)

    # 5. Self-contained hook script + policy + non-destructive .claude/settings.json merge
    hooks_out = dest_claude / "hooks"
    hooks_out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template_root / ".github" / "hooks" / "scripts" / "guardrail_check.py", hooks_out / "guardrail_check.py")
    (hooks_out / "policy.json").write_text(json.dumps(_build_policy(mapping), indent=2) + "\n", encoding="utf-8")
    _merge_claude_settings(dest_claude / "settings.json")


def _merge_cursor_hooks(hooks_path: Path) -> None:
    data: Dict[str, Any] = {"version": 1, "hooks": {}}
    if hooks_path.is_file():
        try:
            loaded = json.loads(hooks_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except ValueError as exc:
            raise ValueError(f"Existing {hooks_path} is not valid JSON: {exc}") from exc

    data.setdefault("version", 1)
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError(f"Existing {hooks_path} has non-object 'hooks' field")

    cmd = "python3 .cursor/hooks/guardrail_check.py"
    desired = {
        "preToolUse": {
            "command": cmd,
            "matcher": "Shell|Read|Write",
            "timeout": 10,
            "failClosed": True,
        },
        "beforeTabFileRead": {
            "command": cmd,
            "timeout": 10,
            "failClosed": True,
        },
        "postToolUse": {
            "command": cmd,
            "matcher": "Write",
            "timeout": 10,
        },
    }

    for event, entry in desired.items():
        entries = hooks.setdefault(event, [])
        if not isinstance(entries, list):
            raise ValueError(f"Existing {hooks_path} has non-list hooks.{event}")
        already_present = any(
            isinstance(item, dict) and "guardrail_check.py" in str(item.get("command", ""))
            for item in entries
        )
        if not already_present:
            entries.append(entry)

    hooks_path.parent.mkdir(parents=True, exist_ok=True)
    hooks_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _emit_cursor_target(
    template_root: Path,
    dest_dir: Path,
    mapping: Dict[str, str],
    agent_specs: List[Dict[str, Any]],
    instructions: List[Dict[str, str]],
    *,
    include_adapt_skill: bool,
    clean: bool,
) -> None:
    dest_cursor = dest_dir / ".cursor"
    if clean and dest_cursor.exists():
        shutil.rmtree(dest_cursor)
    dest_cursor.mkdir(parents=True, exist_ok=True)

    # 1. Project rules (.cursor/rules/*.mdc)
    rules_out = dest_cursor / "rules"
    if rules_out.exists():
        shutil.rmtree(rules_out)
    rules_out.mkdir(parents=True, exist_ok=True)

    contract_mdc = (
        "---\n"
        f"description: Non-negotiable Operating Contract guardrails for {mapping['SYSTEM_NAME']}\n"
        "alwaysApply: true\n"
        "---\n"
        f"# {mapping['SYSTEM_NAME']} Operating Contract\n\n"
        "Read `AGENTS.md` and `.github/knowledge-layer/AGENT_OPERATING_CONTRACT.md` before acting.\n"
        f"- Production (`{mapping['PROD_ENV']}`) is strictly read-only; work only in `{mapping['ENVIRONMENTS']}`.\n"
        f"- Produce `{mapping['ARTIFACT']}` only via `{mapping['GENERATION_METHOD']}`; humans execute every live apply.\n"
        "- Never print secrets or paste large artifacts into chat; cite paths under `output/` or `.github/agent-outputs/`.\n"
    )
    (rules_out / "operating-contract.mdc").write_text(contract_mdc, encoding="utf-8")

    for instr in instructions:
        glob = instr["applyTo"]
        if glob == ".github/agents/**/*.agent.md":
            glob = ".cursor/agents/**/*.md"
        elif glob == ".github/skills/**":
            glob = ".cursor/skills/**"
        body = instr["body"].replace(".github/agents/", ".cursor/agents/").replace(".github/skills/", ".cursor/skills/")
        content = (
            "---\n"
            f"description: {instr['description']}\n"
            f'globs: "{glob}"\n'
            "alwaysApply: false\n"
            "---\n"
            f"{body}"
        )
        (rules_out / f"{instr['stem']}.mdc").write_text(content, encoding="utf-8")

    # 2. Subagents (.cursor/agents/<name>.md)
    agents_out = dest_cursor / "agents"
    if agents_out.exists():
        shutil.rmtree(agents_out)
    agents_out.mkdir(parents=True, exist_ok=True)

    for spec in agent_specs:
        is_readonly = "edit" not in spec["tools"] and "execute" not in spec["tools"] and "*" not in spec["tools"]
        fm_lines = [
            "---",
            f"name: {spec['name']}",
            f"description: {spec['description']}",
            f"model: {spec['model'] if spec.get('model') else 'inherit'}",
        ]
        if is_readonly:
            fm_lines.append("readonly: true")
        fm_lines.append("---")
        body = spec["body"].replace(".github/skills/", ".cursor/skills/")
        (agents_out / f"{spec['name']}.md").write_text("\n".join(fm_lines) + "\n" + body, encoding="utf-8")

    # 3. Skills (.cursor/skills/)
    _copy_rendered_skills(template_root, dest_cursor / "skills", mapping, include_adapt_skill=include_adapt_skill)

    # 4. Self-contained hook script + policy + non-destructive .cursor/hooks.json merge
    hooks_out = dest_cursor / "hooks"
    hooks_out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template_root / ".github" / "hooks" / "scripts" / "guardrail_check.py", hooks_out / "guardrail_check.py")
    (hooks_out / "policy.json").write_text(json.dumps(_build_policy(mapping), indent=2) + "\n", encoding="utf-8")
    _merge_cursor_hooks(dest_cursor / "hooks.json")


def _emit_codex_target(
    template_root: Path,
    dest_dir: Path,
    mapping: Dict[str, str],
    *,
    include_adapt_skill: bool,
    clean: bool,
) -> None:
    dest_agents_dir = dest_dir / ".agents"
    if clean and dest_agents_dir.exists():
        shutil.rmtree(dest_agents_dir)
    _copy_rendered_skills(
        template_root,
        dest_agents_dir / "skills",
        mapping,
        include_adapt_skill=include_adapt_skill,
    )


def adapt_framework(
    template_root: Path,
    dest_dir: Path,
    config: Dict[str, object],
    *,
    clean: bool = False,
    targets: Sequence[str] | None = None,
) -> Path:
    placeholders_raw = config.get("placeholders") or {}
    if not isinstance(placeholders_raw, dict):
        raise ValueError("'placeholders' must be a JSON object")

    mapping: Dict[str, str] = {str(k): str(v) for k, v in placeholders_raw.items()}
    missing = [k for k in CORE_PLACEHOLDERS if not mapping.get(k)]
    if missing:
        raise ValueError(f"Missing required placeholder values: {', '.join(missing)}")

    raw_opt = config.get("optional_archetypes") or []
    if not isinstance(raw_opt, list):
        raise ValueError("'optional_archetypes' must be a JSON list")
    selected_optional = sorted(set(str(x) for x in raw_opt))
    unknown_opt = set(selected_optional) - OPTIONAL_ARCHETYPES
    if unknown_opt:
        raise ValueError(f"Unknown optional archetypes: {', '.join(sorted(unknown_opt))}")

    tools_overrides_raw = config.get("tools_overrides") or {}
    if not isinstance(tools_overrides_raw, dict):
        raise ValueError("'tools_overrides' must be a JSON object mapping agent names to tool lists")
    model_tiers_raw = config.get("model_tiers") or {}
    if not isinstance(model_tiers_raw, dict):
        raise ValueError("'model_tiers' must be a JSON object mapping agent names to model names")

    cfg_targets = config.get("targets")
    if targets is not None:
        resolved_targets = normalize_targets(targets)
    elif isinstance(cfg_targets, list):
        resolved_targets = normalize_targets([str(x) for x in cfg_targets])
    elif isinstance(cfg_targets, str):
        resolved_targets = normalize_targets([cfg_targets])
    else:
        resolved_targets = ["copilot"]

    include_framework_ci = bool(config.get("include_framework_ci", False))
    include_adapt_skill = bool(config.get("include_adapt_skill", False))

    dest_dir.mkdir(parents=True, exist_ok=True)
    _copy_canonical_core(template_root, dest_dir, mapping)

    agent_specs = _load_rendered_agents(
        template_root, mapping, selected_optional, tools_overrides_raw, model_tiers_raw
    )
    instructions = _load_rendered_instructions(template_root, mapping)

    if "copilot" in resolved_targets:
        _emit_copilot_target(
            template_root,
            dest_dir,
            mapping,
            selected_optional,
            tools_overrides_raw,
            model_tiers_raw,
            include_framework_ci=include_framework_ci,
            include_adapt_skill=include_adapt_skill,
            clean=clean,
        )
    if "claude" in resolved_targets:
        _emit_claude_target(
            template_root,
            dest_dir,
            mapping,
            agent_specs,
            instructions,
            include_adapt_skill=include_adapt_skill,
            clean=clean,
        )
    if "cursor" in resolved_targets:
        _emit_cursor_target(
            template_root,
            dest_dir,
            mapping,
            agent_specs,
            instructions,
            include_adapt_skill=include_adapt_skill,
            clean=clean,
        )
    if "codex" in resolved_targets:
        _emit_codex_target(
            template_root,
            dest_dir,
            mapping,
            include_adapt_skill=include_adapt_skill,
            clean=clean,
        )

    return dest_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Adapt copilot-agent-framework into a target repository.")
    parser.add_argument("--config", required=True, help="Path to framework.config.json")
    parser.add_argument("--dest", required=True, help="Destination repository path")
    parser.add_argument(
        "--targets",
        help=f"Comma-separated IDE/agent targets ({', '.join(SUPPORTED_TARGETS)}, or 'all'). Defaults to config 'targets' or 'copilot'.",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove and recreate target folders completely (default preserves non-framework files and merges JSON configs)",
    )
    parser.add_argument("--skip-validate", action="store_true", help="Skip post-generation validation")
    args = parser.parse_args()

    template_root = Path(__file__).resolve().parent.parent
    cfg_path = Path(args.config).resolve()
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    dest = Path(args.dest).resolve()
    cli_targets = [args.targets] if args.targets else None

    adapt_framework(template_root, dest, config, clean=args.clean, targets=cli_targets)
    if not args.skip_validate:
        errors = validate_instance(dest, is_template=False)
        if errors:
            print("Adapted framework validation FAILED:", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
            return 1

    print(f"Successfully adapted framework into {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
