"""Automated validation and guardrail tests for copilot-agent-framework."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / ".github" / "hooks" / "scripts"))

import guardrail_check  # noqa: E402
import init_framework  # noqa: E402
import validate_framework  # noqa: E402


class TestFrameworkValidation(unittest.TestCase):
    def test_root_template_is_valid(self) -> None:
        errors = validate_framework.validate_instance(ROOT, is_template=True)
        self.assertEqual(errors, [])

    def test_config_generator_example_has_no_placeholders_and_is_valid(self) -> None:
        ex = ROOT / "examples" / "config-generator"
        errors = validate_framework.validate_instance(ex, is_template=False)
        self.assertEqual(errors, [])

    def test_k8s_example_has_no_placeholders_and_is_valid(self) -> None:
        ex = ROOT / "examples" / "k8s-manifest-generator"
        errors = validate_framework.validate_instance(ex, is_template=False)
        self.assertEqual(errors, [])

    def test_init_framework_generates_valid_adapted_repo(self) -> None:
        cfg = {
            "optional_archetypes": ["Research"],
            "placeholders": {
                "SYSTEM_NAME": "DbtViewGen",
                "VERSION": "2.0",
                "ARTIFACT": "BigQuery authorized view DDL",
                "PLATFORM": "BigQuery",
                "ENVIRONMENTS": "dev, test",
                "PROD_ENV": "prod",
                "GENERATION_METHOD": "CALL ops.sp_build_view()",
                "LIVE_MODE": "live",
                "OFFLINE_MODE": "offline",
                "STANDALONE_TRIGGER": "one-off cost lookup",
                "STANDALONE_AUTH": "BQ_AUDIT_TOKEN env var",
                "SOURCES": "approved dbt docs and BigQuery metadata",
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "adapted"
            init_framework.adapt_framework(ROOT, dest, cfg)
            errors = validate_framework.validate_instance(dest, is_template=False)
            self.assertEqual(errors, [])
            self.assertTrue((dest / ".github" / "agents" / "Research.agent.md").is_file())
            self.assertFalse((dest / ".github" / "agents" / "Triage.agent.md").exists())
            orch_txt = (dest / ".github" / "agents" / "Orchestrator.agent.md").read_text(encoding="utf-8")
            self.assertIn("'Research'", orch_txt)
            policy = json.loads((dest / ".github" / "hooks" / "policy.json").read_text(encoding="utf-8"))
            self.assertIn("prod", policy["prod_identifiers"])

    def test_examples_match_init_framework_output_without_drift(self) -> None:
        for name in ("config-generator", "k8s-manifest-generator"):
            ex = ROOT / "examples" / name
            cfg = json.loads((ex / "framework.config.json").read_text(encoding="utf-8"))
            with tempfile.TemporaryDirectory() as tmp:
                gen = Path(tmp) / name
                init_framework.adapt_framework(ROOT, gen, cfg)
                for generated_file in sorted(gen.rglob("*")):
                    if generated_file.is_file() and "__pycache__" not in generated_file.parts:
                        rel = generated_file.relative_to(gen)
                        self.assertEqual(
                            generated_file.read_text(encoding="utf-8"),
                            (ex / rel).read_text(encoding="utf-8"),
                            f"Worked example drift detected in examples/{name}/{rel}",
                        )

    def test_validator_catches_unsupported_frontmatter_and_missing_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "bad"
            cfg = json.loads((ROOT / "examples" / "config-generator" / "framework.config.json").read_text(encoding="utf-8"))
            init_framework.adapt_framework(ROOT, dest, cfg)
            bad_agent = dest / ".github" / "agents" / "CodeReview.agent.md"
            bad_agent.write_text(
                "---\nname: CodeReview\ndescription: Bad\nuser-invocable: false\ntags: [bad]\ntools: ['read', 'execute']\n---\n**Banner**\n",
                encoding="utf-8",
            )
            errors = validate_framework.validate_instance(dest, is_template=False)
            joined = "\n".join(errors)
            self.assertIn("unsupported frontmatter keys ['tags']", joined)
            self.assertIn("must NOT have 'execute' tool", joined)


class TestGuardrailHook(unittest.TestCase):
    POLICY = {
        "system_name": "TestSys",
        "prod_identifiers": ["prod", "production", "prd-cluster"],
        "protected_secret_files": [".env", "token.json", "client_secret.json", "credentials.json"],
    }

    def test_blocks_prod_apply_and_live_mutations(self) -> None:
        blocked = [
            "kubectl apply -f out.yaml -n prod",
            "kubectl delete deployment web -n staging",
            "gcloud run services replace service.yaml --region us-central1",
            "gcloud run deploy api --image gcr.io/p/api --project prod",
            "terraform apply -auto-approve",
            "git push origin main --force",
            "rm -rf /",
        ]
        for cmd in blocked:
            allowed, reason = guardrail_check.evaluate_pre_tool_use(
                {"hook_event_name": "PreToolUse", "tool_name": "bash", "tool_input": {"command": cmd}},
                self.POLICY,
            )
            self.assertFalse(allowed, f"Expected block for: {cmd}")
            self.assertTrue(reason)

    def test_allows_sanctioned_read_only_and_dry_run_commands(self) -> None:
        allowed_cmds = [
            "gcloud run services describe checkout-api --region us-central1 --format=export",
            "kubectl diff --dry-run=server -f output/deployment.yaml -n staging",
            "kubectl get pods -n prod",
            "terraform plan -out=tfplan",
            "python3 scripts/validate_framework.py",
            "git commit -m 'update prod guardrail docs and deploy checklist'",
        ]
        for cmd in allowed_cmds:
            allowed, reason = guardrail_check.evaluate_pre_tool_use(
                {"hook_event_name": "PreToolUse", "tool_name": "terminal", "tool_input": {"command": cmd}},
                self.POLICY,
            )
            self.assertTrue(allowed, f"Unexpectedly blocked {cmd}: {reason}")

    def test_blocks_secret_file_reads_and_env_echo(self) -> None:
        for payload in (
            {"tool_name": "read_file", "tool_input": {"path": ".env"}},
            {"tool_name": "read_file", "tool_input": {"path": "/app/client_secret.json"}},
            {"tool_name": "bash", "tool_input": {"command": "cat .env"}},
            {"tool_name": "bash", "tool_input": {"command": "echo $GEMINI_API_KEY"}},
            {"tool_name": "bash", "tool_input": {"command": "cat certs/server.pem"}},
        ):
            allowed, _ = guardrail_check.evaluate_pre_tool_use(payload, self.POLICY)
            self.assertFalse(allowed, f"Expected secret block for {payload}")

    def test_allows_env_example_read(self) -> None:
        allowed, reason = guardrail_check.evaluate_pre_tool_use(
            {"tool_name": "read_file", "tool_input": {"path": ".env.example"}},
            self.POLICY,
        )
        self.assertTrue(allowed, reason)

    def test_hook_cli_exits_2_on_deny_and_0_on_allow(self) -> None:
        hook_script = ROOT / ".github" / "hooks" / "scripts" / "guardrail_check.py"
        deny_proc = subprocess.run(
            [sys.executable, str(hook_script)],
            input=json.dumps(
                {"hook_event_name": "PreToolUse", "tool_name": "bash", "tool_input": {"command": "kubectl apply -f x.yaml"}}
            ),
            text=True,
            capture_output=True,
            cwd=str(ROOT),
        )
        self.assertEqual(deny_proc.returncode, 2)
        out = json.loads(deny_proc.stdout)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

        allow_proc = subprocess.run(
            [sys.executable, str(hook_script)],
            input=json.dumps(
                {"hook_event_name": "PreToolUse", "tool_name": "bash", "tool_input": {"command": "git status"}}
            ),
            text=True,
            capture_output=True,
            cwd=str(ROOT),
        )
        self.assertEqual(allow_proc.returncode, 0)

    def test_post_tool_use_flags_leading_dash_in_agent_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / ".github" / "agent-outputs" / "03-code-review-feedback.md"
            bad.parent.mkdir(parents=True)
            bad.write_text("---\ntitle: bad\n---\n# Review\n", encoding="utf-8")
            warn = guardrail_check.evaluate_post_tool_use(
                {"hook_event_name": "PostToolUse", "tool_name": "edit", "tool_input": {"path": str(bad)}}
            )
            self.assertIsNotNone(warn)
            self.assertIn("starts with '---'", warn)


if __name__ == "__main__":
    unittest.main()
