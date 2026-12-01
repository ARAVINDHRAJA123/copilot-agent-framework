---
name: human-apply-gate
description: Prepare the human-apply checklist, pre-flight checks, exact apply command, and rollback procedure for Deployment without executing live writes.
---
# Human Apply Gate Skill

Used by the `Deployment` agent when preparing `.github/agent-outputs/05-deployment.md`.

## Required Sections in `05-deployment.md`
Start with `# Deployment Plan & Apply Gate` (no leading `---`):
1. **Target & Scope** — Non-prod environment (`{{ENVIRONMENTS}}`), never `{{PROD_ENV}}`; exact artifact path in `output/`.
2. **Pre-Apply Verification** — Confirm `CodeReview`, `DevelopmentReview` (`APPROVED`), and `Testing` all passed cleanly.
3. **Human Apply Command** — Exact command(s) for the human operator to run after inspecting the artifact. Agents must NOT execute this command.
4. **Post-Apply Smoke Check** — Read-only verification command confirming the change took effect cleanly.
5. **Rollback Procedure** — Exact command/revision to restore the prior known-good state if verification fails.
6. **Production Promotion Path** — Note that production (`{{PROD_ENV}}`) updates happen strictly through version control / CI/CD after review.
