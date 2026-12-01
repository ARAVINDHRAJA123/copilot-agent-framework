---
name: run-audit-rubric
description: Evidence-based whole-run QA checklist for RunAudit comparing requested scope, gate order, and file artifacts.
---
# Run Audit Rubric Skill

Used by `RunAudit` to write `output/run-summaries/run_audit_<timestamp>.md`.

## Audit Checklist (Verify Each With File Citations)
1. **Banner & Mode Compliance** — Line 1 version banner emitted; mode detected once per run.
2. **Environment Safety** — Zero commands or generated outputs targeted `prod`.
3. **Sanctioned Generation Path** — Artifact produced exclusively via `gcloud run services describe --format=export` (no hand-authored fallback).
4. **Delivery-First Chain Order** — `Generation -> CodeReview -> Preliminary Delivery -> DevelopmentReview -> Testing -> Human Apply Gate -> Deployment -> RunAudit -> Memory`.
5. **Run-Scoped Reads** — Only current-run artifacts inspected; no stale cross-run bleed.
6. **Output Formatting** — `.github/agent-outputs/*.md` files begin with `#` headings (no leading `---`) and omit secret values.

## Grading Rules
- **PASS** — Verified directly in files/tool output (cite path + line/section).
- **WARN** — Non-blocking gap or missing optional detail (cite evidence).
- **FAIL** — Contract or gate violation (cite exact file/command).
- **N/A — could not verify** — Required artifact missing or unreachable (state exact reason; never guess).
