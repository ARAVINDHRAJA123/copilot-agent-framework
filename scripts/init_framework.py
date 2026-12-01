#!/usr/bin/env python3
"""Bootstrap and adapt copilot-agent-framework into a target directory.

Replaces all template placeholders deterministically across `.github/`, `AGENTS.md`,
and `.github/hooks/policy.json`, copies the chosen core/optional agents, skills,
instructions, and hooks, and validates the generated result with zero unresolved
placeholders.
"""

from __future__ import annotations

import argparse
import json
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

TEXT_SUFFIXES = {".md", ".json", ".yml", ".yaml", ".py"}


def render_text(content: str, mapping: Dict[str, str]) -> str:
    for key, val in mapping.items():
        content = content.replace(f"{{{{{key}}}}}", val)
    return content


def adapt_framework(template_root: Path, dest_dir: Path, config: Dict[str, object]) -> Path:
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
    selected_optional = set(str(x) for x in raw_opt)
    unknown_opt = selected_optional - OPTIONAL_ARCHETYPES
    if unknown_opt:
        raise ValueError(f"Unknown optional archetypes: {', '.join(sorted(unknown_opt))}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_github = dest_dir / ".github"
    if dest_github.exists():
        shutil.rmtree(dest_github)
    shutil.copytree(template_root / ".github", dest_github)

    # Remove repository CI from adapted example outputs unless requested
    ci_file = dest_github / "workflows" / "ci.yml"
    if ci_file.exists() and not config.get("include_framework_ci", False):
        ci_file.unlink()

    # Remove unselected optional role archetypes
    for archetype in OPTIONAL_ARCHETYPES - selected_optional:
        p = dest_github / "agents" / f"{archetype}.agent.md"
        if p.exists():
            p.unlink()

    # Remove adapt-framework skill inside adapted outputs (optional; keep apply/audit skills)
    adapt_skill = dest_github / "skills" / "adapt-framework"
    if adapt_skill.exists() and not config.get("include_adapt_skill", False):
        shutil.rmtree(adapt_skill)

    # Copy AGENTS.md and .gitignore
    shutil.copy2(template_root / "AGENTS.md", dest_dir / "AGENTS.md")
    if not (dest_dir / ".gitignore").exists() and (template_root / ".gitignore").exists():
        shutil.copy2(template_root / ".gitignore", dest_dir / ".gitignore")

    # Apply placeholder substitutions to all copied files
    for path in list(dest_github.rglob("*")) + [dest_dir / "AGENTS.md"]:
        if path.is_file() and path.suffix in TEXT_SUFFIXES:
            txt = path.read_text(encoding="utf-8")
            path.write_text(render_text(txt, mapping), encoding="utf-8")

    # Register any selected optional archetypes in Orchestrator's subagent allowlist
    if selected_optional:
        orch_path = dest_github / "agents" / "Orchestrator.agent.md"
        if orch_path.is_file():
            orch_txt = orch_path.read_text(encoding="utf-8")
            extras = ", ".join(f"'{a}'" for a in sorted(selected_optional))
            orch_txt = orch_txt.replace("'StandaloneTool']", f"'StandaloneTool', {extras}]", 1)
            orch_path.write_text(orch_txt, encoding="utf-8")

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
    parser.add_argument("--skip-validate", action="store_true", help="Skip post-generation validation")
    args = parser.parse_args()

    template_root = Path(__file__).resolve().parent.parent
    cfg_path = Path(args.config).resolve()
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    dest = Path(args.dest).resolve()

    adapt_framework(template_root, dest, config)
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
