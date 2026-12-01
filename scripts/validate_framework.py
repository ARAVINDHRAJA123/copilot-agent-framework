#!/usr/bin/env python3
"""Validate copilot-agent-framework structure, schemas, guardrails, and multi-IDE targets.

Zero external dependencies (Python 3 stdlib only). Works on both the root template
(`is_template=True`) and adapted repositories / worked examples (`is_template=False`)
across Copilot (`.github/`), Claude Code (`CLAUDE.md` + `.claude/`), Cursor (`.cursor/`),
and OpenAI Codex (`AGENTS.md` + `.agents/skills/`).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


SUPPORTED_TARGETS = ("copilot", "claude", "cursor", "codex")

ALLOWED_AGENT_KEYS = {
    "name",
    "description",
    "tools",
    "agents",
    "handoffs",
    "model",
    "user-invocable",
    "disable-model-invocation",
    "target",
    "mcp-servers",
    "hooks",
}

ALLOWED_CLAUDE_AGENT_KEYS = {
    "name",
    "description",
    "tools",
    "disallowedTools",
    "model",
    "permissionMode",
    "maxTurns",
    "autoCompactWindow",
    "skills",
    "mcpServers",
    "hooks",
    "memory",
    "background",
    "omitClaudeMd",
    "effort",
    "isolation",
    "color",
    "initialPrompt",
    "experimental",
}

ALLOWED_CURSOR_AGENT_KEYS = {
    "name",
    "description",
    "model",
    "readonly",
    "is_background",
}

ALLOWED_TOOLS = {
    "read",
    "search",
    "edit",
    "execute",
    "agent",
    "web",
    "todo",
    "*",
}

READ_ONLY_REVIEW_AGENTS = {"CodeReview", "DevelopmentReview", "RunAudit", "Development", "Memory"}
OPTIONAL_ARCHETYPES = {"Research", "Conversational", "Ingestion", "Monitoring", "Triage", "Reporting"}

PLACEHOLDER_RE = re.compile(r"(?<!\$)\{\{[A-Za-z0-9_ -]+\}\}")
WIN_OUTPUT_RE = re.compile(r"output\\")

CONTRACT_HEADINGS = (
    "## 1. Environment safety",
    "## 2. One sanctioned generation path",
    "## 3. Human-apply gate",
    "## 4. No hallucination",
    "## 5. Source of truth",
    "## 6. Output discipline",
    "## 7. Version banner",
    "## 8. Delivery-first",
    "## 11. Secrets",
)


def parse_scalar(raw: str) -> Any:
    val = raw.strip()
    if val in ("true", "True"):
        return True
    if val in ("false", "False"):
        return False
    if (val.startswith("'") and val.endswith("'")) or (val.startswith('"') and val.endswith('"')):
        return val[1:-1]
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [parse_scalar(part) for part in inner.split(",")]
    return val


def parse_frontmatter(text: str) -> Tuple[Optional[Dict[str, Any]], str, Optional[str]]:
    """Parse minimal YAML frontmatter from Markdown. Returns (data, body, error)."""
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return None, text, "Missing opening '---' YAML frontmatter"
    lines = text.splitlines()
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return None, text, "Missing closing '---' YAML frontmatter"

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :])
    data: Dict[str, Any] = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line.startswith(" ") or line.startswith("\t"):
            return None, body, f"Unexpected indentation in frontmatter line {i + 2}: {line!r}"
        if ":" not in line:
            return None, body, f"Invalid YAML mapping line {i + 2}: {line!r}"
        key, rest = line.split(":", 1)
        key = key.strip()
        rest = rest.strip()
        if rest:
            data[key] = parse_scalar(rest)
            i += 1
            continue

        # Block list (either strings or dicts, e.g., handoffs / agents / paths / skills)
        items: List[Any] = []
        i += 1
        while i < len(fm_lines):
            sub = fm_lines[i]
            if not sub.strip() or sub.lstrip().startswith("#"):
                i += 1
                continue
            if not (sub.startswith(" ") or sub.startswith("\t")):
                break
            stripped = sub.strip()
            if stripped.startswith("- "):
                item_body = stripped[2:].strip()
                if ":" in item_body and not (item_body.startswith('"') or item_body.startswith("'")):
                    obj: Dict[str, Any] = {}
                    k, v = item_body.split(":", 1)
                    obj[k.strip()] = parse_scalar(v)
                    i += 1
                    while i < len(fm_lines):
                        nxt = fm_lines[i]
                        if not nxt.strip():
                            i += 1
                            continue
                        if nxt.startswith("    ") and not nxt.strip().startswith("- ") and ":" in nxt:
                            nk, nv = nxt.strip().split(":", 1)
                            obj[nk.strip()] = parse_scalar(nv)
                            i += 1
                        else:
                            break
                    items.append(obj)
                else:
                    items.append(parse_scalar(item_body))
                    i += 1
            else:
                return None, body, f"Malformed nested YAML item at line {i + 2}: {sub!r}"
        data[key] = items
    return data, body, None


def _validate_skills_dir(root: Path, skills_dir: Path, label: str, errors: List[str]) -> None:
    if not skills_dir.is_dir():
        errors.append(f"[{label}] Missing {skills_dir.relative_to(root)}/ directory")
        return
    skill_dirs = sorted(p for p in skills_dir.iterdir() if p.is_dir())
    if not skill_dirs:
        errors.append(f"[{label}] No skill folders found under {skills_dir.relative_to(root)}/")
        return
    for sdir in skill_dirs:
        skill_md = sdir / "SKILL.md"
        if not skill_md.is_file():
            errors.append(f"[{label}] Skill folder {skill_md.parent.relative_to(root)} missing SKILL.md")
            continue
        fm, _, err = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
        if err:
            errors.append(f"[{label}] {skill_md.relative_to(root)}: {err}")
            continue
        assert fm is not None
        if fm.get("name") != sdir.name:
            errors.append(f"[{label}] {skill_md.relative_to(root)}: name '{fm.get('name')}' != dir '{sdir.name}'")
        if not fm.get("description"):
            errors.append(f"[{label}] {skill_md.relative_to(root)}: missing description")


def _validate_copilot_target(root: Path, label: str, errors: List[str]) -> None:
    for rel in (
        ".github/copilot-instructions.md",
        ".github/hooks/guardrails.json",
        ".github/hooks/policy.json",
        ".github/hooks/scripts/guardrail_check.py",
    ):
        if not (root / rel).exists():
            errors.append(f"[{label}] Missing required file: {rel}")

    hooks_json = root / ".github/hooks/guardrails.json"
    if hooks_json.is_file():
        try:
            data = json.loads(hooks_json.read_text(encoding="utf-8"))
            hooks_map = data.get("hooks", {})
            if "PreToolUse" not in hooks_map:
                errors.append(f"[{label}] .github/hooks/guardrails.json missing PreToolUse hook")
        except ValueError as exc:
            errors.append(f"[{label}] Invalid JSON in .github/hooks/guardrails.json: {exc}")

    policy_json = root / ".github/hooks/policy.json"
    if policy_json.is_file():
        try:
            pdata = json.loads(policy_json.read_text(encoding="utf-8"))
            if not isinstance(pdata.get("prod_identifiers"), list):
                errors.append(f"[{label}] .github/hooks/policy.json missing prod_identifiers list")
        except ValueError as exc:
            errors.append(f"[{label}] Invalid JSON in .github/hooks/policy.json: {exc}")

    instr_dir = root / ".github/instructions"
    if not instr_dir.is_dir():
        errors.append(f"[{label}] Missing .github/instructions/ directory")
    else:
        for ipath in sorted(instr_dir.glob("*.instructions.md")):
            fm, _, err = parse_frontmatter(ipath.read_text(encoding="utf-8"))
            if err:
                errors.append(f"[{label}] {ipath.relative_to(root)}: {err}")
            elif not fm or not fm.get("applyTo"):
                errors.append(f"[{label}] {ipath.relative_to(root)}: missing 'applyTo' property")

    _validate_skills_dir(root, root / ".github/skills", label, errors)

    agents_dir = root / ".github/agents"
    agent_files = sorted(agents_dir.glob("*.agent.md")) if agents_dir.is_dir() else []
    if not agent_files:
        errors.append(f"[{label}] No .agent.md files found under .github/agents/")
        return

    agents_by_name: Dict[str, Dict[str, Any]] = {}
    for apath in agent_files:
        raw = apath.read_text(encoding="utf-8")
        rel = apath.relative_to(root)
        if WIN_OUTPUT_RE.search(raw):
            errors.append(f"[{label}] {rel}: contains Windows backslash path 'output\\' (use 'output/')")

        fm, body, err = parse_frontmatter(raw)
        if err:
            errors.append(f"[{label}] {rel}: {err}")
            continue
        assert fm is not None

        unknown = set(fm.keys()) - ALLOWED_AGENT_KEYS
        if unknown:
            errors.append(f"[{label}] {rel}: unsupported frontmatter keys {sorted(unknown)}")

        name = fm.get("name")
        desc = fm.get("description")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"[{label}] {rel}: missing 'name'")
        if not isinstance(desc, str) or not desc.strip():
            errors.append(f"[{label}] {rel}: missing 'description'")

        tools = fm.get("tools")
        if not isinstance(tools, list) or not tools:
            errors.append(f"[{label}] {rel}: must declare non-empty least-privilege 'tools' list")
        else:
            for t in tools:
                if t not in ALLOWED_TOOLS and not str(t).startswith("mcp:"):
                    errors.append(f"[{label}] {rel}: unexpected tool '{t}'")
            if name in READ_ONLY_REVIEW_AGENTS and "execute" in tools:
                errors.append(f"[{label}] {rel}: read-only/review agent must NOT have 'execute' tool")

        if "user-invocable" not in fm or not isinstance(fm["user-invocable"], bool):
            errors.append(f"[{label}] {rel}: must set boolean 'user-invocable'")

        if "**Banner" not in body:
            errors.append(f"[{label}] {rel}: missing line-1 Banner specification")

        if isinstance(name, str):
            agents_by_name[name] = fm

    if "Orchestrator" not in agents_by_name:
        errors.append(f"[{label}] Missing required Orchestrator agent")
    else:
        orch = agents_by_name["Orchestrator"]
        subagents = orch.get("agents")
        if not isinstance(subagents, list) or not subagents:
            errors.append(f"[{label}] Orchestrator must declare 'agents' allowlist")
        else:
            for target in subagents:
                if target not in agents_by_name:
                    errors.append(f"[{label}] Orchestrator 'agents' references unknown agent '{target}'")

    for aname, fm in agents_by_name.items():
        handoffs = fm.get("handoffs") or []
        if not isinstance(handoffs, list):
            errors.append(f"[{label}] {aname}: 'handoffs' must be a list")
            continue
        for h in handoffs:
            if not isinstance(h, dict) or not h.get("label") or not h.get("agent") or not h.get("prompt"):
                errors.append(f"[{label}] {aname}: handoff entry missing label/agent/prompt")
            elif h["agent"] not in agents_by_name and h["agent"] != "agent":
                errors.append(f"[{label}] {aname}: handoff target '{h['agent']}' not found")


def _parse_tool_list(val: Any) -> List[str]:
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str):
        return [x.strip() for x in val.split(",") if x.strip()]
    return []


def _validate_claude_target(root: Path, label: str, errors: List[str]) -> None:
    for rel in (
        "CLAUDE.md",
        ".claude/settings.json",
        ".claude/hooks/guardrail_check.py",
        ".claude/hooks/policy.json",
    ):
        if not (root / rel).exists():
            errors.append(f"[{label}] Claude target missing required file: {rel}")

    settings_path = root / ".claude/settings.json"
    if settings_path.is_file():
        try:
            sdata = json.loads(settings_path.read_text(encoding="utf-8"))
            pre = (sdata.get("hooks") or {}).get("PreToolUse") or []
            has_guard = any(
                isinstance(g, dict)
                and any(
                    isinstance(h, dict) and "guardrail_check.py" in str(h.get("command", ""))
                    for h in (g.get("hooks") or [])
                )
                for g in pre
            )
            if not has_guard:
                errors.append(f"[{label}] .claude/settings.json missing PreToolUse guardrail_check.py hook")
        except ValueError as exc:
            errors.append(f"[{label}] Invalid JSON in .claude/settings.json: {exc}")

    _validate_skills_dir(root, root / ".claude/skills", label, errors)

    rules_dir = root / ".claude/rules"
    if rules_dir.is_dir():
        for rpath in sorted(rules_dir.glob("*.md")):
            fm, _, err = parse_frontmatter(rpath.read_text(encoding="utf-8"))
            if err:
                errors.append(f"[{label}] {rpath.relative_to(root)}: {err}")
            elif fm is not None:
                unknown = set(fm.keys()) - {"paths"}
                if unknown:
                    errors.append(f"[{label}] {rpath.relative_to(root)}: Claude rules only support 'paths' frontmatter, found {sorted(unknown)}")

    agents_dir = root / ".claude/agents"
    agent_files = sorted(agents_dir.glob("*.md")) if agents_dir.is_dir() else []
    if not agent_files:
        errors.append(f"[{label}] No .md subagent files found under .claude/agents/")
        return

    for apath in agent_files:
        raw = apath.read_text(encoding="utf-8")
        rel = apath.relative_to(root)
        fm, _, err = parse_frontmatter(raw)
        if err or fm is None:
            errors.append(f"[{label}] {rel}: {err}")
            continue
        unknown = set(fm.keys()) - ALLOWED_CLAUDE_AGENT_KEYS
        if unknown:
            errors.append(f"[{label}] {rel}: unsupported Claude subagent keys {sorted(unknown)}")
        name = fm.get("name")
        desc = fm.get("description")
        if not isinstance(name, str) or not name.strip() or ":" in name or name.startswith("-"):
            errors.append(f"[{label}] {rel}: invalid Claude subagent 'name'")
        if not isinstance(desc, str) or not desc.strip():
            errors.append(f"[{label}] {rel}: missing 'description'")
        tools = _parse_tool_list(fm.get("tools"))
        disallowed = _parse_tool_list(fm.get("disallowedTools"))
        if name in READ_ONLY_REVIEW_AGENTS:
            if "Bash" in tools:
                errors.append(f"[{label}] {rel}: read-only/review Claude subagent must NOT list 'Bash' in tools")
            if "Bash" not in disallowed:
                errors.append(f"[{label}] {rel}: read-only/review Claude subagent must list 'Bash' in disallowedTools")


def _validate_cursor_target(root: Path, label: str, errors: List[str]) -> None:
    for rel in (
        ".cursor/hooks.json",
        ".cursor/hooks/guardrail_check.py",
        ".cursor/hooks/policy.json",
    ):
        if not (root / rel).exists():
            errors.append(f"[{label}] Cursor target missing required file: {rel}")

    hooks_path = root / ".cursor/hooks.json"
    if hooks_path.is_file():
        try:
            hdata = json.loads(hooks_path.read_text(encoding="utf-8"))
            if hdata.get("version") != 1:
                errors.append(f"[{label}] .cursor/hooks.json must set integer 'version': 1")
            pre = (hdata.get("hooks") or {}).get("preToolUse") or []
            has_guard = any(
                isinstance(h, dict)
                and "guardrail_check.py" in str(h.get("command", ""))
                and h.get("failClosed") is True
                for h in pre
            )
            if not has_guard:
                errors.append(f"[{label}] .cursor/hooks.json missing failClosed preToolUse guardrail_check.py hook")
        except ValueError as exc:
            errors.append(f"[{label}] Invalid JSON in .cursor/hooks.json: {exc}")

    rules_dir = root / ".cursor/rules"
    if not rules_dir.is_dir():
        errors.append(f"[{label}] Missing .cursor/rules/ directory")
    else:
        stray_md = sorted(rules_dir.glob("*.md"))
        for sp in stray_md:
            errors.append(f"[{label}] {sp.relative_to(root)}: Cursor ignores plain .md in .cursor/rules/ (use .mdc)")
        mdc_files = sorted(rules_dir.glob("*.mdc"))
        if not mdc_files:
            errors.append(f"[{label}] No .mdc rule files found under .cursor/rules/")
        for mpath in mdc_files:
            fm, _, err = parse_frontmatter(mpath.read_text(encoding="utf-8"))
            if err or fm is None:
                errors.append(f"[{label}] {mpath.relative_to(root)}: {err}")
                continue
            if not fm.get("description"):
                errors.append(f"[{label}] {mpath.relative_to(root)}: missing 'description'")
            if not isinstance(fm.get("alwaysApply"), bool):
                errors.append(f"[{label}] {mpath.relative_to(root)}: missing boolean 'alwaysApply'")
            if fm.get("alwaysApply") is False and not fm.get("globs"):
                errors.append(f"[{label}] {mpath.relative_to(root)}: scoped .mdc rule missing 'globs'")

    _validate_skills_dir(root, root / ".cursor/skills", label, errors)

    agents_dir = root / ".cursor/agents"
    agent_files = sorted(agents_dir.glob("*.md")) if agents_dir.is_dir() else []
    if not agent_files:
        errors.append(f"[{label}] No .md subagent files found under .cursor/agents/")
        return
    for apath in agent_files:
        fm, _, err = parse_frontmatter(apath.read_text(encoding="utf-8"))
        rel = apath.relative_to(root)
        if err or fm is None:
            errors.append(f"[{label}] {rel}: {err}")
            continue
        unknown = set(fm.keys()) - ALLOWED_CURSOR_AGENT_KEYS
        if unknown:
            errors.append(f"[{label}] {rel}: unsupported Cursor subagent keys {sorted(unknown)}")
        if not fm.get("name") or not fm.get("description"):
            errors.append(f"[{label}] {rel}: Cursor subagent missing 'name' or 'description'")


def _validate_codex_target(root: Path, label: str, errors: List[str]) -> None:
    _validate_skills_dir(root, root / ".agents/skills", label, errors)
    agents_md = root / "AGENTS.md"
    if agents_md.is_file() and agents_md.stat().st_size > 8192:
        errors.append(f"[{label}] AGENTS.md exceeds 8 KB ({agents_md.stat().st_size} bytes); keep concise for Codex byte budget")


def validate_instance(root: Path, *, is_template: bool) -> List[str]:
    errors: List[str] = []
    label = str(root)

    # 1. Canonical core files (required for all targets)
    for rel in (
        "AGENTS.md",
        ".github/knowledge-layer/AGENT_OPERATING_CONTRACT.md",
    ):
        if not (root / rel).exists():
            errors.append(f"[{label}] Missing required file: {rel}")

    contract_path = root / ".github/knowledge-layer/AGENT_OPERATING_CONTRACT.md"
    if contract_path.is_file():
        contract_txt = contract_path.read_text(encoding="utf-8")
        for heading in CONTRACT_HEADINGS:
            if heading not in contract_txt:
                errors.append(f"[{label}] Operating Contract missing guardrail section '{heading}'")

    # 2. Target-specific validation (auto-detect installed targets; always validate Copilot in template mode)
    has_copilot = is_template or (root / ".github/agents").is_dir() or (root / ".github/copilot-instructions.md").is_file()
    has_claude = (root / ".claude").is_dir() or (root / "CLAUDE.md").is_file()
    has_cursor = (root / ".cursor").is_dir()
    has_codex = (root / ".agents/skills").is_dir()

    if not any((has_copilot, has_claude, has_cursor, has_codex)):
        errors.append(f"[{label}] No supported IDE target directory detected (.github/agents, .claude, .cursor, .agents/skills)")
    if has_copilot:
        _validate_copilot_target(root, label, errors)
    if has_claude:
        _validate_claude_target(root, label, errors)
    if has_cursor:
        _validate_cursor_target(root, label, errors)
    if has_codex:
        _validate_codex_target(root, label, errors)

    # 3. Adapted-mode strict placeholder check across all managed files
    if not is_template:
        check_paths: List[Path] = []
        for single in ("AGENTS.md", "CLAUDE.md"):
            p = root / single
            if p.is_file():
                check_paths.append(p)
        for folder in (".github", ".claude", ".cursor", ".agents"):
            fdir = root / folder
            if fdir.is_dir():
                check_paths.extend(sorted(fdir.rglob("*")))

        for rpath in check_paths:
            if not rpath.is_file():
                continue
            if rpath.suffix not in (".md", ".mdc", ".json", ".yml", ".yaml", ".py"):
                continue
            txt = rpath.read_text(encoding="utf-8", errors="ignore")
            hits = PLACEHOLDER_RE.findall(txt)
            if hits:
                errors.append(f"[{label}] {rpath.relative_to(root)}: unresolved placeholders {sorted(set(hits))}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate copilot-agent-framework template and examples.")
    parser.add_argument("target", nargs="?", help="Optional path to an adapted repository to validate strictly.")
    args = parser.parse_args()

    if args.target:
        target = Path(args.target).resolve()
        errors = validate_instance(target, is_template=False)
    else:
        repo_root = Path(__file__).resolve().parent.parent
        errors = validate_instance(repo_root, is_template=True)
        examples_dir = repo_root / "examples"
        if examples_dir.is_dir():
            for ex in sorted(p for p in examples_dir.iterdir() if p.is_dir()):
                errors.extend(validate_instance(ex, is_template=False))

    if errors:
        print("Framework validation FAILED:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print("Framework validation PASSED cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
