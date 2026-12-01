#!/usr/bin/env python3
"""Bootstrap and adapt copilot-agent-framework into a target directory.

Non-destructively installs or updates framework-managed files under `.github/`
and `AGENTS.md` (preserving existing repo workflows, CODEOWNERS, dependabot,
and templates unless `--clean` is explicitly passed), replaces all template
placeholders, applies optional `tools_overrides` / `model_tiers`, and validates
zero unresolved placeholders.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List

from validate_framework import OPTIONAL_ARCHETYPES, validate_instance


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

TEXT_SUFFIXES = {".md", ".json", ".yml", ".yaml", ".py"}


def render_text(content: str, mapping: Dict[str, str]) -> str:
    for key, val in mapping.items():
        content = content.replace(f"{{{{{key}}}}}", val)
    return content


def _copy_managed_github(template_github: Path, dest_github: Path, *, include_framework_ci: bool, clean: bool) -> None:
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


def _sync_orchestrator_optional_archetypes(orch_path: Path, selected_optional: List[str]) -> None:
    if not selected_optional or not orch_path.is_file():
        return
    orch_txt = orch_path.read_text(encoding="utf-8")

    # 1. Update YAML frontmatter `agents: [...]` allowlist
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

    # 2. Keep `## Managed agents (closed list)` prose in sync with frontmatter
    extras_md = ", ".join(f"`{a}`" for a in selected_optional)
    orch_txt = re.sub(
        r"(## Managed agents \(closed list\)\n[^\n.]+)(\.)",
        lambda m: f"{m.group(1)}, {extras_md}{m.group(2)}",
        orch_txt,
        count=1,
    )
    orch_path.write_text(orch_txt, encoding="utf-8")


def _apply_agent_overrides(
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


def adapt_framework(
    template_root: Path,
    dest_dir: Path,
    config: Dict[str, object],
    *,
    clean: bool = False,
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

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_github = dest_dir / ".github"
    _copy_managed_github(
        template_root / ".github",
        dest_github,
        include_framework_ci=bool(config.get("include_framework_ci", False)),
        clean=clean,
    )

    # Remove unselected optional role archetypes
    for archetype in OPTIONAL_ARCHETYPES - set(selected_optional):
        p = dest_github / "agents" / f"{archetype}.agent.md"
        if p.exists():
            p.unlink()

    # Remove adapt-framework skill inside adapted outputs (optional; keep apply/audit skills)
    adapt_skill = dest_github / "skills" / "adapt-framework"
    if adapt_skill.exists() and not config.get("include_adapt_skill", False):
        shutil.rmtree(adapt_skill)

    # Copy AGENTS.md and .gitignore (preserve existing .gitignore)
    shutil.copy2(template_root / "AGENTS.md", dest_dir / "AGENTS.md")
    if not (dest_dir / ".gitignore").exists() and (template_root / ".gitignore").exists():
        shutil.copy2(template_root / ".gitignore", dest_dir / ".gitignore")

    # Collect framework-managed files only so unrelated repo files in .github/ are untouched
    managed_paths: List[Path] = [dest_dir / "AGENTS.md"]
    for subdir in MANAGED_GITHUB_SUBDIRS:
        sub_path = dest_github / subdir
        if sub_path.is_dir():
            managed_paths.extend(sub_path.rglob("*"))
    for rel in MANAGED_GITHUB_FILES:
        fpath = dest_github / rel
        if fpath.is_file():
            managed_paths.append(fpath)

    for path in managed_paths:
        if path.is_file() and path.suffix in TEXT_SUFFIXES:
            txt = path.read_text(encoding="utf-8")
            path.write_text(render_text(txt, mapping), encoding="utf-8")

    # Register selected optional archetypes in Orchestrator frontmatter and prose
    _sync_orchestrator_optional_archetypes(dest_github / "agents" / "Orchestrator.agent.md", selected_optional)

    # Apply optional per-agent tools and model tier overrides
    _apply_agent_overrides(dest_github / "agents", tools_overrides_raw, model_tiers_raw)

    # Customize policy.json prod_identifiers accurately from PROD_ENV
    policy_path = dest_github / "hooks" / "policy.json"
    if policy_path.is_file():
        prod_tokens = [p.strip() for p in mapping["PROD_ENV"].split(",") if p.strip()]
        prod_ids = list(dict.fromkeys([*prod_tokens, "prod", "production"]))
        policy_data = {
            "system_name": mapping["SYSTEM_NAME"],
            "prod_identifiers": prod_ids,
            "protected_secret_files": [".env", "token.json", "client_secret.json", "credentials.json"],
        }
        policy_path.write_text(json.dumps(policy_data, indent=2) + "\n", encoding="utf-8")

    return dest_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Adapt copilot-agent-framework into a target repository.")
    parser.add_argument("--config", required=True, help="Path to framework.config.json")
    parser.add_argument("--dest", required=True, help="Destination repository path")
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove and recreate destination .github/ completely (default preserves non-framework files)",
    )
    parser.add_argument("--skip-validate", action="store_true", help="Skip post-generation validation")
    args = parser.parse_args()

    template_root = Path(__file__).resolve().parent.parent
    cfg_path = Path(args.config).resolve()
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    dest = Path(args.dest).resolve()

    adapt_framework(template_root, dest, config, clean=args.clean)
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
